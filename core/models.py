from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """
    Mirror of ePHC's core.User model.
    Managed = False means Django will NOT create or alter this table —
    it already exists in the shared database from ePHC.
    """

    class Meta:
        managed = False
        db_table = "core_user"
