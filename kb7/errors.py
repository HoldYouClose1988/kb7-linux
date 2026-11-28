"""Exceptions raised by the kb7 driver."""


class KB7Error(Exception):
    """Base class for all driver errors."""


class DeviceNotFound(KB7Error):
    """No KB7 config interface is visible (unplugged, in use elsewhere, or no permission)."""


class ChecksumError(KB7Error):
    """A report's trailing 16-bit sum does not match its contents."""


class ProtocolError(KB7Error):
    """The device answered with something the driver does not expect."""


class NotReady(KB7Error):
    """The device never reported ready after a block select."""
