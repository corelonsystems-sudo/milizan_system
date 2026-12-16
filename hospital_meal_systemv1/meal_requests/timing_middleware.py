import logging
import time

from django.conf import settings
from django.db import connection

logger = logging.getLogger('hospital.performance')


class SlowRequestLoggingMiddleware:
    """Log requests that take longer than SLOW_REQUEST_THRESHOLD seconds."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path or ''
        if path.startswith('/static/') or path.startswith('/media/'):
            return self.get_response(request)

        start = time.monotonic()
        query_count = [0]
        db_time = [0.0]

        def wrapper(execute, sql, params, many, context):
            t0 = time.monotonic()
            try:
                return execute(sql, params, many, context)
            finally:
                query_count[0] += 1
                db_time[0] += time.monotonic() - t0

        try:
            with connection.execute_wrapper(wrapper):
                response = self.get_response(request)
        except Exception:
            raise
        finally:
            elapsed = time.monotonic() - start
            threshold = getattr(settings, 'SLOW_REQUEST_THRESHOLD', 3.0)
            if elapsed >= threshold:
                try:
                    user = getattr(request, 'user', None)
                    username = user.get_username() if user and user.is_authenticated else '-'
                    logger.warning(
                        'SLOW %s %s %.2fs status=%s user=%s queries=%d db=%.2fs',
                        request.method, path, elapsed,
                        getattr(locals().get('response', None), 'status_code', '-'),
                        username, query_count[0], db_time[0],
                    )
                except Exception:
                    pass

        return response
