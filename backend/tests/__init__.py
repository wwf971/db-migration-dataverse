# DMT_TEST_BACKEND: the apis the tests call are answered by a backend over http (tests/backend_http.py,
# doc/dmt_impl_rust.md#tests-held-to-python): installed before any test imports api_call
import os

from dmt.example_package import example_package_ensure

# the example data lies apart from the backend (example-data/python/dmt_example): importable by the tests
example_package_ensure()

if os.environ.get('DMT_TEST_BACKEND'):
    from tests.backend_http import install

    install()
