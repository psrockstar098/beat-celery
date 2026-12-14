"""beat-celery: Celery broker (Kombu transport) + result backend on BEAT.

    import beat_celery  # registers 'beat' broker transport alias
    app.conf.broker_url = 'beat://127.0.0.1:5555/0'
    app.conf.result_backend = 'beat://127.0.0.1:5555/0'

The result backend also resolves through the ``celery.result_backends``
entry point when the package is installed; without installing use
``beat_celery.backend:BeatBackend+beat://127.0.0.1:5555/0``.
"""
from kombu.transport import TRANSPORT_ALIASES

TRANSPORT_ALIASES.setdefault(
    'beat', 'beat_celery.transport:Transport')

__version__ = '0.1.0'
__all__ = ['__version__']
