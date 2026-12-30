import os
from functools import wraps


def _langfuse_active() -> bool:
    return bool(os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"))


def observe(name: str = None):
    """Version-safe Langfuse @observe decorator (supports both Langfuse v3+/v5+ and v2)."""
    def decorator(func):
        if _langfuse_active():
            try:
                from langfuse import observe as lf_observe
                return lf_observe(name=name)(func)
            except Exception:
                try:
                    from langfuse.decorators import observe as lf_observe_v2
                    return lf_observe_v2(name=name)(func)
                except Exception:
                    pass

        @wraps(func)
        def wrapper(*args, **kwargs):
            return func(*args, **kwargs)

        return wrapper

    return decorator


def flush_telemetry() -> None:
    if not _langfuse_active():
        return
    try:
        from langfuse import get_client
        get_client().flush()
        return
    except Exception:
        pass
    try:
        from langfuse.decorators import langfuse_context
        langfuse_context.flush()
    except Exception:
        pass
