"""Imported first by every offline test: protected integrity state (keys, anchors, used approval nonces) goes to a
fresh temporary folder, never to the real LOCALAPPDATA/VyaparDOC/state."""
import os
import tempfile

if not os.environ.get("VV_STATE_DIR_IS_TEST"):
    os.environ["VV_STATE_DIR"] = tempfile.mkdtemp(prefix="vv_state_")
    os.environ["VV_STATE_DIR_IS_TEST"] = "1"
