"""Values shared by otherwise independent applications."""

# These responses and signed downloads must never be cached by a browser or proxy.
PRIVATE_NO_STORE = "private, no-store"
PRIVATE_NO_STORE_HEADERS = {"Cache-Control": PRIVATE_NO_STORE}

# Largest integer that round-trips exactly through JavaScript JSON clients.
MAX_SAFE_JSON_INTEGER = 9_007_199_254_740_991
