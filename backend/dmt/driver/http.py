"""HTTP sessions shared by sign-in, discovery and the Dataverse driver."""
from __future__ import annotations

import ssl
import sys

import requests

from dmt.core.config import config_get
from dmt.driver.base import DriverError


class _WindowsTrustAdapter(requests.adapters.HTTPAdapter):
    def __init__(self):
        self._context = ssl.create_default_context()
        super().__init__()

    def build_connection_pool_key_attributes(self, request, verify, cert=None):
        host, options = super().build_connection_pool_key_attributes(request, verify, cert)
        if verify is True:
            options['ssl_context'] = self._context
        return host, options


def _is_windows() -> bool:
    # asked here, so a test can stand on Windows without the ssl module (which asks sys.platform
    # itself) reaching for the certificate stores of Windows
    return sys.platform == 'win32'


def session_create() -> requests.Session:
    trust_windows = config_get()['network']['trustWindowsCertificates']
    session = requests.Session()
    if _is_windows() and trust_windows:
        if not hasattr(requests.adapters.HTTPAdapter, 'build_connection_pool_key_attributes'):
            session.close()
            raise DriverError('Windows certificate trust needs requests 2.32.3 or later: python -m pip install "requests>=2.32.3"')
        session.mount('https://', _WindowsTrustAdapter())
    return session
