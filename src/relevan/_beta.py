from __future__ import annotations


class RelevanBetaWarning(UserWarning):
    """Deprecated. No call emits this warning since 0.2.2.

    Before 0.2.2, `client.beta.send_feedback` emitted it on every call. The
    class stays for one release, so code that filters it keeps working. It is
    removed in the next minor release.
    """
