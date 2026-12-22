from django.contrib.auth.models import Permission
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from inventory.models import Warehouse
from products.models import PriceLevel
from quotations.models import QuotationTemplate
from users.demo_data import ROLE_DEFINITIONS, SEED_USERS
from users.models import Role, User


class Command(BaseCommand):
    help = "Crea roles y datos comerciales iniciales sin modificar registros existentes."

    @transaction.atomic
    def handle(self, *args, **options):
        self._seed_system_data()
        for definition in SEED_USERS:
            self._identity_exists(
                definition["username"].strip(),
                definition["email"].strip().lower(),
            )
        self.stdout.write(self.style.SUCCESS("Datos iniciales del sistema verificados."))
        if not User.objects.filter(is_active=True).filter(
            Q(is_superuser=True) | Q(role__code="ADMIN", role__is_active=True)
        ).exclude(password__startswith="!").exists():
            self.stdout.write(self.style.WARNING(
                "No hay un administrador activo con contraseña utilizable. "
                "Si es una instalación nueva, ejecuta "
                ".venv\\Scripts\\python.exe manage.py createsuperuser desde backend "
                "para crear uno con credenciales propias."
            ))

    def _identity_exists(self, username: str, email: str) -> bool:
        # User.save conserva las mayúsculas del username y normaliza el correo.
        # Se comprueban también variantes de capitalización por precaución.
        by_username = set(
            User.objects.filter(username__iexact=username).values_list("username", flat=True)
        )
        by_email = set(
            User.objects.filter(email__iexact=email).values_list("username", flat=True)
        )
        if not by_username and not by_email:
            return False
        if by_username == by_email == {username}:
            return True

        username_owners = ", ".join(sorted(by_username)) or "ninguno"
        email_owners = ", ".join(sorted(by_email)) or "ninguno"
        self.stdout.write(self.style.WARNING(
            f"Conflicto de identidad para la cuenta demo '{username}' ({email}): "
            f"username localizado en [{username_owners}], "
            f"correo localizado en [{email_owners}]. "
            "Se omite la semilla y se conservan las cuentas existentes."
        ))
        return True

    def _seed_system_data(self):
        roles = self._seed_roles()
        self._seed_default_quotation_template()
        self._seed_business_defaults()
        return roles

    def _seed_roles(self) -> dict[str, Role]:
        roles = {}
        all_permissions = Permission.objects.filter(
            content_type__app_label__in=[
                "clients", "inventory", "products", "quotations", "users",
            ]
        )
        for definition in ROLE_DEFINITIONS:
            code = definition["code"]
            role = Role.objects.filter(code=code).first()
            if role is not None:
                roles[code] = role
                continue
            if Role.objects.filter(name__iexact=definition["name"]).exists():
                self.stdout.write(self.style.WARNING(
                    f"Rol {code} omitido: el nombre {definition['name']} "
                    "ya pertenece a otro rol. Se conserva el rol existente."
                ))
                continue

            permission_codes = definition["permissions"]
            permissions = (
                all_permissions if permission_codes is None else self._permissions(permission_codes)
            )
            role = Role.objects.create(
                code=code,
                name=definition["name"],
                description=definition["description"],
                is_active=True,
            )
            role.permissions.set(permissions)
            roles[code] = role
        return roles

    @staticmethod
    def _seed_business_defaults():
        for name, code, description in (
            (
                "Mayorista",
                "MAYORISTA",
                "Nivel para clientes que compran en cantidades mayores.",
            ),
            (
                "Minorista",
                "MINORISTA",
                "Nivel para ventas regulares o por unidad.",
            ),
            (
                "Preferencial",
                "PREFERENCIAL",
                "Nivel para clientes con condiciones comerciales preferentes.",
            ),
        ):
            if not PriceLevel.objects.filter(Q(name__iexact=name) | Q(code__iexact=code)).exists():
                PriceLevel.objects.create(name=name, code=code, description=description)

        if not Warehouse.objects.filter(
            Q(name__iexact="Principal") | Q(code__iexact="PRINCIPAL")
        ).exists():
            Warehouse.objects.create(
                name="Principal",
                code="PRINCIPAL",
                description="Almacén principal de IDESEM.",
            )

    @staticmethod
    def _seed_default_quotation_template():
        # Una instalación que ya tiene plantillas puede haber elegido otra como predeterminada.
        if not QuotationTemplate.objects.exists():
            QuotationTemplate.objects.create(
                name="Cotización profesional IDESEM",
                description="Diseño institucional con datos de pago, condiciones y responsable.",
                is_active=True,
                is_default=True,
            )

    @staticmethod
    def _permissions(permission_codes: tuple[str, ...]):
        permissions = []
        for permission_code in permission_codes:
            app_label, codename = permission_code.split(".", maxsplit=1)
            permission = Permission.objects.filter(
                content_type__app_label=app_label,
                codename=codename,
            ).first()
            if not permission:
                raise CommandError(f"No existe el permiso configurado: {permission_code}")
            permissions.append(permission)
        return permissions
