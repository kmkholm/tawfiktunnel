"""
TawfikTunnel - expose your local web server to the internet with a public URL.

Developed by Dr. Mohammed Tawfik.

A pure-Python tunneling system: client, server, CLI and desktop GUI, built on
the standard library only.
"""

from .brand import AUTHOR, PRODUCT_NAME, VERSION
from .client import ClientOptions, TunnelClient, TunnelError

__all__ = [
    "AUTHOR",
    "PRODUCT_NAME",
    "VERSION",
    "ClientOptions",
    "TunnelClient",
    "TunnelError",
]
__version__ = VERSION
__author__ = AUTHOR
