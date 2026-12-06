from django.http import HttpRequest, HttpResponse
from django.middleware.csrf import CsrfViewMiddleware
from ninja.errors import HttpError


def require_csrf_token(request: HttpRequest) -> None:
    response = CsrfViewMiddleware(lambda _request: HttpResponse()).process_view(
        request,
        lambda _request: None,
        (),
        {},
    )
    if response is not None:
        raise HttpError(403, 'CSRF verification failed')
