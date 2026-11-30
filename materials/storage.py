"""S3 storage that signs URLs against a browser-reachable endpoint."""

from functools import cached_property

from django.conf import settings
from storages.backends.s3 import S3Storage


class SignedURLStorage(S3Storage):
    """S3 storage whose signed URLs use the public endpoint.

    Storage operations (save, delete, exists) go to
    ``AWS_S3_ENDPOINT_URL``, which in Docker is an internal host name.
    Browsers cannot resolve it, so presigned URLs are built against
    ``AWS_S3_PUBLIC_ENDPOINT_URL``. Signing is a local operation and sends
    no requests.
    """

    @cached_property
    def url_storage(self):
        public_endpoint = getattr(
            settings,
            "AWS_S3_PUBLIC_ENDPOINT_URL",
            None,
        )
        if not public_endpoint or public_endpoint == self.endpoint_url:
            return self
        return S3Storage(endpoint_url=public_endpoint)

    def url(self, name, parameters=None, expire=None, http_method=None):
        return self.url_storage.url(
            name,
            parameters=parameters,
            expire=expire,
            http_method=http_method,
        )
