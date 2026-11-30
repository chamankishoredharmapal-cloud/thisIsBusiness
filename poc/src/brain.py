"""POC brain: Pipecat pipeline (context aggregators + OpenAI-compatible LLM service -> local llama-server) with the
mock Vyapar tools registered as Pipecat functions. The LLM does ALL understanding (references, corrections,
clarification, tool choice); deterministic code in mock_tools does validation, permissions and execution.

Text mode: each user turn is pushed as an LLMMessagesAppendFrame; the turn ends when the LLM finishes a response
that made no function calls. The same pipeline takes STT/TTS processors in voice mode (see voice_poc.py).
"""
from __future__ import annotations

import asyncio
import json
import os
import time

from pipecat.frames.frames import (EndFrame, FunctionCallsStartedFrame, LLMFullResponseEndFrame,
                                   LLMFullResponseStartFrame, LLMMessagesAppendFrame, LLMTextFrame, MetricsFrame,
                                   TranscriptionFrame)
from pipecat.metrics.metrics import LLMUsageMetricsData, TTFBMetricsData
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineParams, PipelineTask
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.frames.frames import FunctionCallResultProperties, TTSSpeakFrame
from pipecat.services.llm_service import FunctionCallParams
from pipecat.services.ollama.llm import OLLamaLLMService

from mock_tools import TOOLS, MockVyapar

OLLAMA_URL = "http://127.0.0.1:11434/v1"
MODEL = "qwen3-4b-vyapar"        # created locally from models\Qwen3-4B-Instruct-2507-Q4_K_M.gguf (see Modelfile)

SYSTEM = """You operate Vyapar billing for a textile shop by calling tools. The shopkeeper speaks; you act immediately.
Each user message starts with [SCREEN]: the live Vyapar state. Trust it.
- Do what is asked right away with tool calls. Do NOT ask "Yes?" or ask permission for normal edits.
- You may call several tools in one turn (e.g. set_customer then add_item).
- Pass names exactly as spoken; the tool resolves them. To put any item on the bill, call add_item.
- If a tool returns candidates or NOT_FOUND, ask one short question with the options. Never pick for the user.
- Ask a short question only when a needed value is missing or the request is unclear.
- Only the ACTIVE bill can be edited; use switch_bill first for another open bill. Rows are numbered from 1. "that"/"it" = the item or value just discussed.
- "next/new/another bill" = new_bill. "remove X" = remove_row. Only "cancel/discard the bill" = cancel_bill.
- If a tool FAILED, nothing changed: say so briefly, retry only if the user asks.
- If a dialog is open, say so and wait.
- New party/item ONLY when the user says create/new: prepare_party/prepare_item, read the preview, then wait. commit_master only after the user says "approve".
- You cannot save, print, share or delete invoices: say the shopkeeper does that in Vyapar.
- Reply in at most 8 words, e.g. "Done.", "Added." or a short question naming the options."""


OK_STATUSES = {"OK", "CREATED", "CANCELLED"}


def confirm_text(results: list) -> str:
    """Short spoken confirmation from tool results that all succeeded (used to skip the 2nd LLM round)."""
    parts = []
    for name, args, res in results:
        it = res.get("item") if isinstance(res.get("item"), dict) else {}
        q = lambda v: f"{float(v):g}"  # noqa: E731
        if name == "add_item":
            parts.append(f"Added {q(it['qty'])} {it['item'].removeprefix('VT ')}")
        elif name == "set_qty":
            parts.append(f"{it['item'].removeprefix('VT ')} now {q(it['qty'])}")
        elif name == "set_rate":
            parts.append(f"{it['item'].removeprefix('VT ')} rate {q(it['rate'])}")
        elif name == "set_tax":
            parts.append(f"GST {q(it['tax'])} percent")
        elif name == "remove_row":
            parts.append(f"Removed {res['removed'].removeprefix('VT ')}")
        elif name == "set_customer":
            parts.append(f"Customer {res['customer'].removeprefix('VT ')}")
        elif name == "new_bill":
            parts.append("New bill")
        elif name == "switch_bill":
            parts.append(f"On {res['active'].removeprefix('VT ')}")
        elif name == "cancel_bill":
            parts.append(f"Bill cancelled. Now {res['now_active'].removeprefix('VT ')}")
        elif name == "commit_master":
            parts.append(f"Created {res['name']}")
    return (". ".join(parts) + ".") if parts else "Done."


class BatchAwareOllama(OLLamaLLMService):
    """Pipecat's Ollama service, plus: records how many tool calls the model emitted in this response BEFORE the
    handlers run (the FunctionCallsStartedFrame can reach downstream processors after the first handler)."""

    on_batch = None

    async def run_function_calls(self, function_calls):
        if self.on_batch:
            self.on_batch(len(function_calls))
        return await super().run_function_calls(function_calls)


TOOL_NAMES = [t["function"]["name"] for t in TOOLS]
_PSEUDO = __import__("re").compile(r"^\W*(" + "|".join(TOOL_NAMES) + r")\s*\(")


def _may_be_pseudo_call(text: str) -> bool:
    t = text.lstrip(" `*\n")
    return any(n.startswith(t[:len(n)]) for n in TOOL_NAMES) if len(t) < 20 and t else bool(_PSEUDO.match(t))


class TurnWatcher(FrameProcessor):
    """Sits after the LLM: collects reply text and signals when a full response had no function calls.
    Holds text back until it is clearly not a tool call written as text (Qwen sometimes does that); such a reply is
    dropped, never spoken, and the model is asked once to make a real tool call."""

    def __init__(self):
        super().__init__()
        self.text, self.calls_in_resp, self.done = [], 0, asyncio.Event()
        self.first_token_t = None
        self.metrics: list[dict] = []
        self.resp_t0 = None
        self.llm_ran = True        # voice: True = the next transcription starts a new user turn
        self.batch_expected, self.batch = 0, []
        self.held, self.pseudo, self.nudges, self.pseudo_count = [], False, 0, 0

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, MetricsFrame):
            for d in frame.data:
                if isinstance(d, TTFBMetricsData) and "Ollama" in (d.processor or "") and d.value:
                    self.metrics.append({"t": time.perf_counter(), "ttfb_s": round(d.value, 2)})
                elif isinstance(d, LLMUsageMetricsData):
                    self.metrics.append({"t": time.perf_counter(), "prompt_tokens": d.value.prompt_tokens,
                                         "completion_tokens": d.value.completion_tokens})
        if isinstance(frame, LLMFullResponseStartFrame):
            self.llm_ran = True
            self.resp_t0 = time.perf_counter()
            self.metrics.append({"t": self.resp_t0, "llm_call_start": True})
            self.calls_in_resp = 0
        elif isinstance(frame, FunctionCallsStartedFrame):
            self.calls_in_resp += 1
        elif isinstance(frame, TTSSpeakFrame) and getattr(frame, "_poc_confirm", False):
            self.text.append(frame.text)
            if self.first_token_t is None:
                self.first_token_t = time.perf_counter()
            self.done.set()
        elif isinstance(frame, LLMTextFrame):
            self.text.append(frame.text)
            self.held.append(frame)
            so_far = "".join(self.text)
            if self.pseudo or _may_be_pseudo_call(so_far):
                if _PSEUDO.match(so_far.lstrip(" `*\n")):
                    self.pseudo = True
                return                                   # hold back: maybe a tool call written as text
            if self.first_token_t is None:
                self.first_token_t = time.perf_counter()
            for f in self.held:
                await self.push_frame(f, direction)
            self.held = []
            return
        elif isinstance(frame, LLMFullResponseEndFrame):
            reply = "".join(self.text).strip()
            if self.pseudo and self.calls_in_resp == 0 and self.nudges < 1:
                self.nudges += 1
                self.pseudo_count += 1
                self.held, self.text, self.pseudo = [], [], False
                await self.push_frame(frame, direction)
                await self.push_frame(LLMMessagesAppendFrame(messages=[{"role": "user", "content":
                    "[SYSTEM] That was text, not a tool call. Make the actual tool call now."}], run_llm=True),
                    direction)
                return
            for f in self.held:                          # short replies that only looked like a call prefix
                await self.push_frame(f, direction)
            self.held, self.pseudo = [], False
            if self.calls_in_resp == 0 and reply:
                if self.first_token_t is None:
                    self.first_token_t = time.perf_counter()
                self.done.set()
        await self.push_frame(frame, direction)


class ScreenInjector(FrameProcessor):
    """Voice mode: before the user's words reach the context, (1) hand the HEARD words to the tool gate (approval /
    confirmation checks use what the user actually said), (2) prefix the live [SCREEN] state, like text mode."""

    def __init__(self, brain: "Brain"):
        super().__init__()
        self.brain = brain

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, TranscriptionFrame) and direction == FrameDirection.DOWNSTREAM and frame.text.strip():
            b, text = self.brain, frame.text.strip()
            b.heard.append((time.perf_counter(), text))
            if b.watch.llm_ran:            # first segment of a new user turn
                b.watch.llm_ran = False
                b.mock.begin_turn(text)
                b._trim()
                frame.text = f"[SCREEN] {b.mock.state_line()}\n{text}"
            else:                          # more segments of the same turn (a pause inside one sentence)
                b.mock.user_text += " " + text
                if b.mock.recent_user:
                    b.mock.recent_user[-1] = b.mock.user_text
        await self.push_frame(frame, direction)


class Brain:
    def __init__(self, mock: MockVyapar | None = None, log=print, model=MODEL, front=None, back=None,
                 user_params=None, params=None, fast_confirm=False):
        """front: processors before the context (voice: mic, VAD, Whisper); back: after the LLM (voice: TTS, speaker)."""
        self.mock = mock or MockVyapar()
        self.model = model
        self.fast_confirm = fast_confirm
        self.voice = bool(back)
        self.log = log
        self.heard: list = []
        # Pipecat's Ollama service -> the LOCAL Ollama server only (loopback). No API key, no cloud provider.
        self.llm = BatchAwareOllama(base_url=OLLAMA_URL,
                                    settings=OLLamaLLMService.Settings(model=model, temperature=0.1,
                                                                       max_completion_tokens=120))
        self.tool_log = []
        for t in TOOLS:
            self.llm.register_function(t["function"]["name"], self._handler)
        from pipecat.adapters.schemas.function_schema import FunctionSchema
        from pipecat.adapters.schemas.tools_schema import ToolsSchema
        tools = ToolsSchema(standard_tools=[
            FunctionSchema(name=t["function"]["name"], description=t["function"]["description"],
                           properties=t["function"]["parameters"]["properties"],
                           required=t["function"]["parameters"]["required"]) for t in TOOLS])
        self.context = LLMContext(messages=[{"role": "system", "content": SYSTEM}], tools=tools)
        self.agg = LLMContextAggregatorPair(self.context, user_params=user_params)
        self.watch = TurnWatcher()

        def _on_batch(n):
            self.watch.batch_expected, self.watch.batch = n, []
        self.llm.on_batch = _on_batch
        # voice: mic -> VAD -> Whisper -> context -> LLM -> SAPI -> speaker -> context
        procs = list(front or []) + [self.agg.user(), self.llm, self.watch] + list(back or [])
        self.pipeline = Pipeline(procs + [self.agg.assistant()])
        self.task = PipelineTask(self.pipeline, params=params or PipelineParams(enable_metrics=True))
        self.runner = PipelineRunner(handle_sigint=False)
        self._run = None

    async def _handler(self, params: FunctionCallParams):
        t = time.perf_counter()
        args = dict(params.arguments or {})
        res = self.mock.call(params.function_name, args)
        self.tool_log.append({"name": params.function_name, "args": args, "t": t,
                              "status": res.get("status"), "ms": round((time.perf_counter() - t) * 1000, 1)})
        w = self.watch
        w.batch.append((params.function_name, args, res))
        ok = res.get("status") in OK_STATUSES
        last = len(w.batch) >= w.batch_expected
        all_ok = all(r.get("status") in OK_STATUSES for _, _, r in w.batch)
        if not self.fast_confirm:
            await params.result_callback(res)
            return
        if not ok or (last and not all_ok):
            # something needs explaining or a question: the LLM reads the results and answers
            await params.result_callback(res, properties=FunctionCallResultProperties(run_llm=True))
            return
        await params.result_callback(res, properties=FunctionCallResultProperties(run_llm=False))
        if last and all_ok:
            f = TTSSpeakFrame(confirm_text(w.batch), append_to_context=True)
            f._poc_confirm = True
            await params.llm.push_frame(f)
            if not self.voice:     # no TTS in text mode: record the reply in the context ourselves
                await params.llm.push_frame(LLMMessagesAppendFrame(
                    messages=[{"role": "assistant", "content": f.text}], run_llm=False))

    def warm(self) -> float:
        """Prime Ollama's prompt cache with exactly the system prompt + tools Pipecat will send (same prefix)."""
        import urllib.request
        t = time.perf_counter()
        body = {"model": self.model, "messages": [{"role": "system", "content": SYSTEM},
                                                  {"role": "user", "content": "[SCREEN] warm-up"}],
                "tools": TOOLS, "max_tokens": 1, "temperature": 0.1}
        req = urllib.request.Request(OLLAMA_URL + "/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=300).read()
        return time.perf_counter() - t

    async def start(self, warm=True):
        if warm:
            self.warm_s = await asyncio.to_thread(self.warm)
        self._run = asyncio.create_task(self.runner.run(self.task))
        await asyncio.sleep(0.3)

    async def stop(self):
        await self.task.queue_frame(EndFrame())
        try:
            await asyncio.wait_for(asyncio.shield(self._run), 15)
        except asyncio.TimeoutError:
            await self.task.cancel()
            try:
                await asyncio.wait_for(self._run, 10)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                self._run.cancel()

    def _trim(self, keep=12):
        """Keep the system prompt + the last `keep` user turns (with their tool traffic)."""
        msgs = self.context.get_messages()
        users = [i for i, m in enumerate(msgs) if m.get("role") == "user"]
        if len(users) > keep:
            cut = users[-keep]
            self.context.set_messages([msgs[0]] + msgs[cut:])

    async def turn(self, user_text: str, timeout=120) -> dict:
        self.mock.begin_turn(user_text)
        self._trim()
        self.watch.text, self.watch.done, self.watch.first_token_t = [], asyncio.Event(), None
        self.watch.metrics = []
        self.watch.nudges = 0
        n_tools = len(self.tool_log)
        t0 = time.perf_counter()
        content = f"[SCREEN] {self.mock.state_line()}\n{user_text}"
        await self.task.queue_frame(LLMMessagesAppendFrame(messages=[{"role": "user", "content": content}],
                                                           run_llm=True))
        try:
            await asyncio.wait_for(self.watch.done.wait(), timeout)
            ok = True
        except asyncio.TimeoutError:
            ok = False
        t1 = time.perf_counter()
        reply = "".join(self.watch.text).strip()
        m = self.watch.metrics
        usage = [x for x in m if "completion_tokens" in x]
        return {"user": user_text, "reply": reply, "tools": self.tool_log[n_tools:], "ok": ok,
                "latency_s": round(t1 - t0, 2),
                "first_text_s": round(self.watch.first_token_t - t0, 2) if self.watch.first_token_t else None,
                "llm_calls": sum(1 for x in m if x.get("llm_call_start")),
                "pseudo_calls_caught": self.watch.nudges,
                "ttfb_s": [x["ttfb_s"] for x in m if "ttfb_s" in x],
                "prompt_tokens": [x["prompt_tokens"] for x in usage],
                "completion_tokens": [x["completion_tokens"] for x in usage]}


async def _demo():
    b = Brain()
    await b.start()
    for u in ["Bill for ramraju", "two dhotis", "make that five", "add one silk saree at 2400"]:
        r = await b.turn(u)
        print(json.dumps(r))
    print(b.mock.state_line())
    await b.stop()


if __name__ == "__main__":
    asyncio.run(_demo())
