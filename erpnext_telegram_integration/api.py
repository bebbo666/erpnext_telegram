"""Trusted server-side API for integrations such as Shipment Tracking.
No HTTP/RPC exposure. Caller must have System Manager permissions.
"""
from .outbox import notify_user

__all__ = ["notify_user"]
