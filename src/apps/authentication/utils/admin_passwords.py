import warnings
from getpass import GetPassWarning, getpass

from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import (
    CommonPasswordValidator,
    MinimumLengthValidator,
    validate_password,
)
from django.core.exceptions import ValidationError
from django.core.management.base import CommandError

ADMIN_USERNAME_PATTERN = r"^[a-zA-Z0-9][a-zA-Z0-9._-]{2,63}\Z"


def prompt_password_hash() -> str:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            password = getpass("Admin password: ")
            confirmation = getpass("Confirm admin password: ")
    except (GetPassWarning, EOFError) as error:
        raise CommandError("Run this command in an interactive terminal.") from error

    if password != confirmation:
        raise CommandError("Passwords do not match.")
    if len(password) > 256:
        raise CommandError("Use at most 256 characters.")
    try:
        validate_password(
            password,
            password_validators=[MinimumLengthValidator(15), CommonPasswordValidator()],
        )
    except ValidationError as error:
        raise CommandError(" ".join(error.messages)) from error
    return make_password(password)
