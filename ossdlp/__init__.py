"""OSS-DLP: find secrets and Indian ID numbers in work tools, remove them, keep proof."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("oss-dlp")
except PackageNotFoundError:  # running from a source tree that was never installed
    __version__ = "0.0.0+unknown"
