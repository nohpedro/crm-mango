from io import StringIO

from django.test import TestCase, override_settings
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.core.management.base import CommandError
from rest_framework import status
from rest_framework.test import APITestCase

from inventory.models import Warehouse
from products.models import PriceLevel
from quotations.models import Quotation, QuotationTemplate

from .models import Role, User


class AuthenticationAPITests(APITestCase):
    def setUp(self):
        self.role = Role.objects.create(
            name="Administrador",
            code="ADMIN",
        )
        self.user = User.objects.create_user(
            username="administrador",
            email="admin@idesem.com",
            password="Password123!",
            role=self.role,
        )

    def login(self):
        return self.client.post(
            "/api/v1/auth/login/",
            {
                "username": "administrador",
                "password": "Password123!",
            },
            format="json",
        )

    def test_login_returns_tokens_and_effective_admin_flag(self):
        response = self.login()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)
        self.assertTrue(response.data["user"]["is_admin"])

    def test_login_returns_role_permissions_for_the_frontend(self):
        permission = Permission.objects.get(
            content_type__app_label="clients",
            codename="view_client",
        )
        self.role.permissions.add(permission)

        response = self.login()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("clients.view_client", response.data["user"]["permissions"])

    def test_permission_catalog_hides_internal_django_permissions(self):
        self.client.force_authenticate(self.user)

        response = self.client.get("/api/v1/permissions/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data)
        self.assertNotIn("admin", {item["app_label"] for item in response.data})
        self.assertNotIn("auth", {item["app_label"] for item in response.data})
        quotation_permissions = {
            item["codename"]
            for item in response.data
            if item["app_label"] == "quotations" and item["model"] == "quotation"
        }
        self.assertIn("configure_quotation_document", quotation_permissions)
        self.assertIn("manage_quotation_templates", quotation_permissions)
        self.assertIn("change_quotation_status", quotation_permissions)
        self.assertIn("view_dashboard", quotation_permissions)

    def test_login_rejects_invalid_credentials(self):
        response = self.client.post(
            "/api/v1/auth/login/",
            {
                "username": "administrador",
                "password": "incorrecta",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_refresh_rotates_tokens(self):
        login_response = self.login()
        old_refresh = login_response.data["refresh"]

        response = self.client.post(
            "/api/v1/auth/refresh/",
            {"refresh": old_refresh},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)
        self.assertNotEqual(response.data["refresh"], old_refresh)

    def test_me_returns_superuser_as_admin(self):
        superuser = User.objects.create_superuser(
            username="root",
            email="root@idesem.com",
            password="Password123!",
        )
        self.client.force_authenticate(superuser)

        response = self.client.get("/api/v1/auth/me/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["is_admin"])

    def test_user_cannot_deactivate_itself(self):
        self.client.force_authenticate(self.user)

        response = self.client.patch(
            f"/api/v1/users/{self.user.pk}/",
            {"is_active": False},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("is_active", response.data)


class CorsConfigurationTests(APITestCase):
    @override_settings(CORS_ALLOWED_ORIGINS=["http://localhost:5173"])
    def test_frontend_origin_is_allowed(self):
        response = self.client.options(
            "/api/v1/auth/login/",
            HTTP_ORIGIN="http://localhost:5173",
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
        )

        self.assertEqual(
            response.headers.get("access-control-allow-origin"),
            "http://localhost:5173",
        )


class RolePermissionAPITests(APITestCase):
    def setUp(self):
        role = Role.objects.create(name="Solo clientes", code="CLIENTS")
        role.permissions.add(
            Permission.objects.get(
                content_type__app_label="clients",
                codename="view_client",
            )
        )
        self.user = User.objects.create_user(
            username="cliente-view",
            email="cliente-view@example.com",
            password="Password123!",
            role=role,
        )
        self.client.force_authenticate(self.user)

    def test_role_permission_allows_only_its_assigned_module(self):
        allowed = self.client.get("/api/v1/clients/")
        rejected = self.client.get("/api/v1/catalog/products/")

        self.assertEqual(allowed.status_code, status.HTTP_200_OK)
        self.assertEqual(rejected.status_code, status.HTTP_403_FORBIDDEN)

    def test_dependent_permission_is_not_effective_without_parent_access(self):
        self.user.role.permissions.add(
            Permission.objects.get(
                content_type__app_label="products",
                codename="view_category",
            )
        )
        blocked = self.client.get("/api/v1/catalog/categories/")

        self.user.role.permissions.add(
            Permission.objects.get(
                content_type__app_label="products",
                codename="view_product",
            )
        )
        allowed = self.client.get("/api/v1/catalog/categories/")

        self.assertEqual(blocked.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(allowed.status_code, status.HTTP_200_OK)

    def test_user_and_role_screens_use_assigned_permissions(self):
        users_denied = self.client.get("/api/v1/users/")
        roles_denied = self.client.get("/api/v1/roles/")
        self.assertEqual(users_denied.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(roles_denied.status_code, status.HTTP_403_FORBIDDEN)

        self.user.role.permissions.add(
            Permission.objects.get(
                content_type__app_label="users",
                codename="view_user",
            ),
            Permission.objects.get(
                content_type__app_label="users",
                codename="view_role",
            ),
        )

        self.assertEqual(self.client.get("/api/v1/users/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get("/api/v1/roles/").status_code, status.HTTP_200_OK)

    def test_permission_catalog_requires_role_management_permission(self):
        denied = self.client.get("/api/v1/permissions/")
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        self.user.role.permissions.add(
            Permission.objects.get(
                content_type__app_label="users",
                codename="change_role",
            ),
            Permission.objects.get(
                content_type__app_label="users",
                codename="view_role",
            ),
        )
        allowed = self.client.get("/api/v1/permissions/")
        self.assertEqual(allowed.status_code, status.HTTP_200_OK)

    def test_role_rejects_permissions_without_required_view_access(self):
        admin_role = Role.objects.create(name="Administrador QA", code="ADMIN")
        admin = User.objects.create_user(
            username="admin-permissions",
            email="admin-permissions@example.com",
            password="Password123!",
            role=admin_role,
        )
        self.client.force_authenticate(admin)
        delete_product = Permission.objects.get(
            content_type__app_label="products",
            codename="delete_product",
        )
        view_product = Permission.objects.get(
            content_type__app_label="products",
            codename="view_product",
        )
        view_category = Permission.objects.get(
            content_type__app_label="products",
            codename="view_category",
        )

        without_view = self.client.post(
            "/api/v1/roles/",
            {
                "name": "Elimina productos",
                "code": "DELETE_PRODUCTS",
                "permissions": [delete_product.id],
            },
            format="json",
        )
        category_without_products = self.client.post(
            "/api/v1/roles/",
            {
                "name": "Consulta categorías",
                "code": "VIEW_CATEGORIES",
                "permissions": [view_category.id],
            },
            format="json",
        )
        valid = self.client.post(
            "/api/v1/roles/",
            {
                "name": "Catálogo válido",
                "code": "VALID_CATALOG",
                "permissions": [view_product.id, delete_product.id],
            },
            format="json",
        )

        self.assertEqual(without_view.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Ver Productos", str(without_view.data["permissions"]))
        self.assertEqual(category_without_products.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Ver Productos", str(category_without_products.data["permissions"]))
        self.assertEqual(valid.status_code, status.HTTP_201_CREATED)


class DemoUserSeedCommandTests(TestCase):
    def seed_demo(self, password="SeedTestPassword123!"):
        output = StringIO()
        call_command("seed_demo_users", password=password, stdout=output)
        self.assertNotIn(password, output.getvalue())
        return output.getvalue()

    def seed_system(self):
        output = StringIO()
        call_command("seed_system_data", stdout=output)
        return output.getvalue()

    def user_snapshot(self, user):
        return (
            User.objects.values().get(pk=user.pk),
            set(user.groups.values_list("pk", flat=True)),
            set(user.user_permissions.values_list("pk", flat=True)),
        )

    def test_command_creates_four_primary_users_without_duplicates(self):
        legacy_demo = User.objects.create_user(
            username="demo_admin",
            email="admin.demo@idesem.local",
            password="OldPassword123!",
        )
        legacy_admin = User.objects.create_user(
            username="admin",
            email="admin@seed.idesem.local",
            password="OldPassword123!",
        )
        self.seed_demo()

        self.assertEqual(
            Role.objects.filter(
                code__in=["ADMIN", "C001", "CONF001", "CJ001"]
            ).count(),
            4,
        )
        cashier = User.objects.get(username="cajero")
        self.assertEqual(cashier.role.code, "C001")
        self.assertTrue(cashier.check_password("SeedTestPassword123!"))
        self.assertTrue(
            cashier.role.permissions.filter(
                content_type__app_label="quotations",
                codename="add_quotation",
            ).exists()
        )
        self.assertTrue(
            QuotationTemplate.objects.filter(name="Cotización profesional IDESEM").exists()
        )
        expected_system_roles = {
            "cajero": "C001",
            "jefe": "CJ001",
            "configuraciones": "CONF001",
            "superadmin": "ADMIN",
        }
        for username, role_code in expected_system_roles.items():
            seeded = User.objects.get(username=username)
            self.assertEqual(seeded.role.code, role_code)
            self.assertTrue(seeded.check_password("SeedTestPassword123!"))
        superadmin = User.objects.get(username="superadmin")
        self.assertTrue(superadmin.is_superuser)
        self.assertTrue(superadmin.is_staff)
        self.assertTrue(
            User.objects.get(username="jefe").role.permissions.filter(
                content_type__app_label="inventory",
                codename="change_stock",
            ).exists()
        )
        self.assertEqual(
            PriceLevel.objects.filter(
                name__in=["Mayorista", "Minorista", "Preferencial"]
            ).count(),
            3,
        )
        self.assertEqual(
            Warehouse.objects.filter(name__iexact="Principal").count(),
            1,
        )

        cashier.set_password("AnotherPassword123!")
        cashier.save()
        before = self.user_snapshot(cashier)
        self.seed_system()
        self.seed_demo(password="DifferentSeedPassword123!")

        cashier.refresh_from_db()
        self.assertTrue(cashier.check_password("AnotherPassword123!"))
        self.assertEqual(self.user_snapshot(cashier), before)
        self.assertTrue(User.objects.filter(pk=legacy_demo.pk).exists())
        self.assertTrue(User.objects.filter(pk=legacy_admin.pk).exists())
        self.assertEqual(User.objects.count(), 6)
        self.assertEqual(
            User.objects.filter(username__in=expected_system_roles).count(),
            4,
        )
        self.assertEqual(
            PriceLevel.objects.filter(
                name__in=["Mayorista", "Minorista", "Preferencial"]
            ).count(),
            3,
        )
        self.assertEqual(
            Warehouse.objects.filter(name__iexact="Principal").count(),
            1,
        )

    def test_fresh_production_installation_creates_defaults_without_accounts(self):
        self.assertIn("createsuperuser", self.seed_system())
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(Role.objects.count(), 4)
        self.assertEqual(PriceLevel.objects.count(), 3)
        self.assertEqual(Warehouse.objects.count(), 1)
        self.assertEqual(QuotationTemplate.objects.filter(is_default=True).count(), 1)
        self.seed_system()
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(Role.objects.count(), 4)
        self.assertEqual(PriceLevel.objects.count(), 3)
        self.assertEqual(Warehouse.objects.count(), 1)
        self.assertEqual(QuotationTemplate.objects.count(), 1)

    def test_fresh_demo_installation_creates_four_accounts_once(self):
        self.seed_demo()
        original = {user.pk: self.user_snapshot(user) for user in User.objects.all()}
        self.assertEqual(len(original), 4)
        self.seed_demo(password="NewSeedPassword123!")
        self.assertEqual(
            {user.pk: self.user_snapshot(user) for user in User.objects.all()}, original
        )

    def test_production_does_not_recreate_a_fully_personalized_seed_user(self):
        self.seed_demo()
        cashier = User.objects.get(username="cajero")
        cashier.username = "Arlen"
        cashier.email = "arlen@example.com"
        cashier.save()
        before = self.user_snapshot(cashier)
        self.seed_system()
        self.seed_system()
        self.assertFalse(User.objects.filter(username="cajero").exists())
        self.assertEqual(User.objects.count(), 4)
        self.assertEqual(self.user_snapshot(cashier), before)

    def test_renamed_seed_user_preserves_identity_and_commercial_relationships(self):
        self.seed_demo()
        cashier = User.objects.get(username="cajero")
        custom_role = Role.objects.create(name="Ventas especiales", code="CUSTOM")
        cashier.username = "Arlen"
        cashier.first_name = "Arlen"
        cashier.role = custom_role
        cashier.is_active = False
        cashier.set_password("ArlenPersonalPassword123!")
        cashier.save()
        group = Group.objects.create(name="Ventas")
        cashier.groups.add(group)
        cashier.user_permissions.add(Permission.objects.get(codename="view_quotation"))
        quotation = Quotation.objects.create(client_name="Cliente", created_by=cashier)
        before = self.user_snapshot(cashier)

        for _ in range(2):
            self.assertIn("correo localizado en [Arlen]", self.seed_system())
            warning = self.seed_demo()
            self.assertIn("Conflicto de identidad", warning)
            self.assertIn("correo localizado en [Arlen]", warning)

        self.assertEqual(User.objects.count(), 4)
        self.assertFalse(User.objects.filter(username="cajero").exists())
        self.assertEqual(self.user_snapshot(cashier), before)
        quotation.refresh_from_db()
        self.assertEqual(quotation.created_by_id, cashier.pk)
        self.assertTrue(User.objects.get(pk=cashier.pk).check_password("ArlenPersonalPassword123!"))

    def test_personalized_username_with_different_email_is_never_promoted(self):
        user = User.objects.create_user(
            username="superadmin",
            email="personal@example.com",
            password="PersonalPassword123!",
            first_name="Cuenta personalizada",
            is_active=False,
        )
        before = self.user_snapshot(user)

        for _ in range(2):
            warning = self.seed_demo()
            self.assertIn("Conflicto de identidad", warning)
            self.assertIn("username localizado en [superadmin]", warning)
            self.assertIn("correo localizado en [ninguno]", warning)

        self.seed_system()
        self.assertEqual(self.user_snapshot(user), before)
        self.assertEqual(User.objects.count(), 4)
        self.assertFalse(User.objects.filter(is_superuser=True).exists())

    def test_username_and_email_owned_by_different_users_are_not_merged(self):
        username_owner = User.objects.create_user(
            username="cajero", email="custom@example.com", password="PersonalPassword123!"
        )
        email_owner = User.objects.create_user(
            username="Arlen", email="CAJERO@SEED.IDESEM.LOCAL", password="OtherPassword123!"
        )
        before = [self.user_snapshot(user) for user in (username_owner, email_owner)]

        for _ in range(2):
            production_warning = self.seed_system()
            self.assertIn("username localizado en [cajero]", production_warning)
            self.assertIn("correo localizado en [Arlen]", production_warning)
            warning = self.seed_demo()
            self.assertIn("username localizado en [cajero]", warning)
            self.assertIn("correo localizado en [Arlen]", warning)

        self.assertEqual(User.objects.count(), 5)
        self.assertEqual(
            [self.user_snapshot(user) for user in (username_owner, email_owner)], before
        )

    def test_identity_lookup_detects_case_variants_in_legacy_data(self):
        user = User.objects.create_user(
            username="Cajero", email="other@example.com", password="PersonalPassword123!"
        )
        User.objects.filter(pk=user.pk).update(email="CAJERO@SEED.IDESEM.LOCAL")
        before = self.user_snapshot(user)
        self.assertIn("username localizado en [Cajero]", self.seed_system())
        self.assertIn("correo localizado en [Cajero]", self.seed_demo())
        self.assertFalse(User.objects.filter(username="cajero").exists())
        self.assertEqual(self.user_snapshot(user), before)

    def test_existing_seed_role_and_commercial_configuration_are_preserved(self):
        self.seed_demo()
        cashier = User.objects.get(username="cajero")
        role = cashier.role
        role.name = "Caja personalizada"
        role.description = "Configuración local"
        role.is_active = False
        role.save()
        role.permissions.set([Permission.objects.get(codename="view_client")])
        cashier.is_staff = True
        cashier.is_active = False
        cashier.save()
        level = PriceLevel.objects.get(code="MAYORISTA")
        level.name = "Mayoristas locales"
        level.is_active = False
        level.save()
        warehouse = Warehouse.objects.get(code="PRINCIPAL")
        warehouse.name = "Depósito local"
        warehouse.is_active = False
        warehouse.save()
        template = QuotationTemplate.objects.get(is_default=True)
        template.name = "Plantilla local"
        template.save()
        before = (
            self.user_snapshot(cashier),
            Role.objects.values().get(pk=role.pk),
            set(role.permissions.values_list("pk", flat=True)),
            PriceLevel.objects.values().get(pk=level.pk),
            Warehouse.objects.values().get(pk=warehouse.pk),
            QuotationTemplate.objects.values().get(pk=template.pk),
        )

        self.seed_system()
        self.seed_demo(password="NewSeedPassword123!")

        self.assertEqual(
            (
                self.user_snapshot(cashier),
                Role.objects.values().get(pk=role.pk),
                set(role.permissions.values_list("pk", flat=True)),
                PriceLevel.objects.values().get(pk=level.pk),
                Warehouse.objects.values().get(pk=warehouse.pk),
                QuotationTemplate.objects.values().get(pk=template.pk),
            ),
            before,
        )
        self.assertEqual(QuotationTemplate.objects.count(), 1)

    def test_conflicting_role_name_is_preserved_without_assigning_it(self):
        custom_role = Role.objects.create(name="Cajero", code="PERSONALIZADO")
        self.assertIn("Rol C001 omitido", self.seed_system())
        self.assertIn("no existe el rol esperado C001", self.seed_demo())
        self.assertFalse(Role.objects.filter(code="C001").exists())
        self.assertFalse(User.objects.filter(username="cajero").exists())
        self.assertEqual(Role.objects.get(pk=custom_role.pk).code, "PERSONALIZADO")

    def test_demo_requires_explicit_password(self):
        with self.assertRaises(CommandError):
            call_command("seed_demo_users", stdout=StringIO())
        with self.assertRaises(CommandError):
            self.seed_demo(password=" ")
        self.assertFalse(User.objects.exists())
