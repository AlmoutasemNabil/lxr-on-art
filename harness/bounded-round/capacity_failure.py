"""Recognize uncaught main-thread Java OOMs, including measurement-log interleaving."""
import re


_FATAL = re.compile(
    r'Fatal|Check failed|panic|sanitizer|\b(?:SIG)?(?:SEGV|ABRT|BUS|ILL)\b|'
    r'Abort message|error=mmap', re.IGNORECASE)
_MAIN = re.compile(r'(?:^|\n)Exception in thread "main"[ \t]+')
_PAUSE = re.compile(
    r'LXR_MEAS_PAUSE id=\d+ kind=\d+ tid=\d+ start_wall_ns=\d+ '
    r'end_wall_ns=\d+ wall_ns=\d+ start_cpu_ns=\d+ end_cpu_ns=\d+ '
    r'cpu_ns=\d+ pause_scope=pre_suspend_to_pre_resume')
_WORKER = re.compile(
    r'LXR_MEAS_WORKER event=(?:start|end) tid=\d+ wall_ns=\d+ cpu_ns=\d+')
_OOM = re.compile(r'java\.lang\.OutOfMemoryError(?=[:\s]|$)')


def classify_java_oom(run, stderr, *, launcher_exit_code=None):
    """Return True only for an exit-1 Java OOM with successful per-run cleanup.

    Supply launcher_exit_code when classifying a live controller result. Offline
    records retain the ART exit code; a supplied non-1 outer exit always rejects.
    Only complete known measurement records may interrupt the exception header.
    """
    if (run.get('status') != 'failed' or run.get('exit_code') != 1
            or (launcher_exit_code is not None and launcher_exit_code != 1)
            or run.get('android_data_cleaned') is not True
            or run.get('cleanup_error') or _FATAL.search(stderr)
            or _FATAL.search(str(run.get('error', '')))):
        return False
    for match in _MAIN.finditer(stderr):
        remainder = stderr[match.end():].lstrip(' \t\r\n')
        while remainder:
            if _OOM.match(remainder):
                return True
            line, separator, following = remainder.partition('\n')
            if not separator or not (_PAUSE.fullmatch(line.rstrip('\r'))
                                     or _WORKER.fullmatch(line.rstrip('\r'))):
                break
            remainder = following.lstrip(' \t\r\n')
    return False
