from django.core.management.base import CommandError
from django.db import transaction

from users.demo_data import SEED_USERS
from users.models import User

from .seed_system_data import Command as SeedSystemCommand


class Command(SeedSystemCommand):
    help = "Crea cuentas demo faltantes para pruebas, conservando las cuentas existentes."

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            required=True,
            help="Contraseña explícita para las cuentas demo nuevas.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        password = options["password"]
        if not password.strip():
            raise CommandError("La contraseña de las cuentas demo no puede estar vacía.")

        roles = self._seed_system_data()
        created_users = []
        for definition in SEED_USERS:
            username = definition["username"].strip()
            email = definition["email"].strip().lower()
            if self._identity_exists(username, email):
                continue

            role = roles.get(definition["role_code"])
            if role is None:
                self.stdout.write(self.style.WARNING(
                    f"Cuenta demo '{username}' omitida: no existe el rol esperado "
                    f"{definition['role_code']}."
                ))
                continue

            User.objects.create_user(
                username=username,
                email=email,
                password=password,
                first_name=definition["first_name"],
                last_name=definition["last_name"],
                role=role,
                is_active=True,
                is_staff=definition.get("is_staff", False),
                is_superuser=definition.get("is_superuser", False),
            )
            created_users.append(username)

        self.stdout.write(self.style.SUCCESS("Datos iniciales y cuentas demo verificados."))
        if created_users:
            self.stdout.write("Cuentas demo nuevas: " + ", ".join(created_users))
