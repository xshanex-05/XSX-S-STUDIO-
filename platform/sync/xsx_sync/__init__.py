"""XSX Studio workstation sync server (stdlib only).

Authenticated HTTP(S) bridge between lightweight clients (Android,
Windows companion, scripts) and the workstation that owns the
``.xsx.json`` projects, assets, exports and the Blender render queue.

Security contract: pairing code -> bearer token (only hashes are
stored), every endpoint except ``POST /v1/pair`` requires the token,
non-loopback binds require TLS unless explicitly overridden.
"""
from .server import (MANIFEST_FORMAT, MANIFEST_VERSION, SyncServer,
                     SyncStore, blender_render_command, migrate_manifest,
                     serve)

__all__ = ["MANIFEST_FORMAT", "MANIFEST_VERSION", "SyncServer",
           "SyncStore", "blender_render_command", "migrate_manifest",
           "serve"]
__version__ = "0.1.0"
