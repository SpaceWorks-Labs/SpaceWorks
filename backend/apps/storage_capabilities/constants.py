"""Shared storage streaming limits."""

# Hashing and promoting stored objects share one streaming chunk size.
OBJECT_STREAM_CHUNK_BYTES = 1024 * 1024
