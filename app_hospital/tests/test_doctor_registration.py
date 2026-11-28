"""Alta médica atómica y directorio parametrizado, sin servidor ni datos reales."""
from copy import deepcopy
from datetime import date
import re
from unittest import TestCase, main
from unittest.mock import MagicMock, patch

from app_hospital.db import HospitalService, ServiceError, Settings, pymysql
from app_hospital.doctor_registration import DOCTOR_COLUMNS, create_doctor, doctor_directory


def metadata_field(name, kind="varchar", **changes):
    result = {"name": name, "label": name.replace("_", " ").capitalize(),
              "data_type": kind, "column_type": kind, "nullable": False,
              "default": None, "editable_create": True, "editable_update": True,
              "primary": False, "max_length": 100, "enum_values": [], "reference": None}
    result.update(changes)
    return result


def doctor_metadata():
    return {
        "personal": [
            metadata_field("personal_id", "int", primary=True, editable_create=False),
            metadata_field("numero_empleado", max_length=25),
            metadata_field("departamento_id", "int", column_type="int unsigned",
                           reference={"table": "departamentos", "column": "departamento_id"}),
            metadata_field("nombre"), metadata_field("apellido_paterno"),
            metadata_field("apellido_materno", nullable=True),
            metadata_field("puesto", "enum", enum_values=["MEDICO", "FARMACIA"]),
            metadata_field("telefono", nullable=True, max_length=25),
            metadata_field("email", nullable=True, max_length=150),
            metadata_field("activo", "tinyint", default=1),
        ],
        "medicos": [
            metadata_field("medico_id", "int", column_type="int unsigned", primary=True,
                           reference={"table": "personal", "column": "personal_id"}),
            metadata_field("cedula_profesional", max_length=50),
        ],
        "medico_especialidad": [
            metadata_field("medico_id", "int", column_type="int unsigned", primary=True,
                           reference={"table": "medicos", "column": "medico_id"}),
            metadata_field("especialidad_id", "int", column_type="int unsigned", primary=True,
                           reference={"table": "especialidades", "column": "especialidad_id"}),
        ],
    }


class TransactionCursor:
    def __init__(self, connection):
        self.connection = connection
        self.lastrowid = 0

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, sql, params):
        if sql.startswith('SET @hospital_actor_id='):
            # Session context is not a pending business row.
            return
        table, columns = re.fullmatch(r"INSERT INTO `([a-z_]+)` \((.*?)\) VALUES \(.*\)", sql).groups()
        if table == self.connection.fail_table:
            raise pymysql.err.IntegrityError(self.connection.fail_code, "conflicto de prueba")
        row = dict(zip((column.strip("`") for column in columns.split(",")), params))
        if table == "personal":
            self.lastrowid = row["personal_id"] = 42
        self.connection.pending.append((table, row))


class TransactionConnection:
    """Doble que distingue filas confirmadas y pendientes de una transacción."""
    def __init__(self):
        self.pending = []
        self.saved = []
        self.fail_table = None
        self.fail_code = 1062
        self.begin = MagicMock(side_effect=self.pending.clear)
        self.commit = MagicMock(side_effect=self._commit)
        self.rollback = MagicMock(side_effect=self.pending.clear)
        self.close = MagicMock()

    def _commit(self):
        self.saved.extend(deepcopy(self.pending))
        self.pending.clear()

    def cursor(self):
        return TransactionCursor(self)


class DoctorRegistrationTests(TestCase):
    def setUp(self):
        self.service = HospitalService(Settings())
        self.service._metadata = doctor_metadata()
        self.connection = TransactionConnection()
        self.connect_patch = patch("app_hospital.db.pymysql.connect", return_value=self.connection)
        self.connect = self.connect_patch.start()
        self.addCleanup(self.connect_patch.stop)
        self.values = {"numero_empleado": "MED-042", "departamento_id": 2,
                       "nombre": "Ana", "apellido_paterno": "Soto", "apellido_materno": "Ríos",
                       "telefono": "5512345678", "email": "ana@example.com",
                       "cedula_profesional": "CED-042", "especialidad_id": 3}

    def test_complete_registration_commits_staff_doctor_and_specialty_together(self):
        result = create_doctor(self.service, self.values)
        self.assertEqual(result["medico_id"], 42)
        self.assertTrue(result["especialidad_asignada"])
        self.assertEqual([table for table, _row in self.connection.saved],
                         ["personal", "medicos", "medico_especialidad"])
        staff, doctor, specialty = [row for _table, row in self.connection.saved]
        self.assertEqual((staff["puesto"], staff["activo"]), ("MEDICO", 1))
        self.assertEqual(doctor, {"medico_id": 42, "cedula_profesional": "CED-042"})
        self.assertEqual(specialty, {"medico_id": 42, "especialidad_id": 3})
        self.connection.begin.assert_called_once()
        self.connection.commit.assert_called_once()
        self.connection.rollback.assert_not_called()
        self.connection.close.assert_called_once()
        self.assertNotIn("puesto", self.values)

    def test_specialty_is_optional(self):
        self.values["especialidad_id"] = ""
        result = create_doctor(self.service, self.values)
        self.assertFalse(result["especialidad_asignada"])
        self.assertEqual(len(self.connection.saved), 2)

    def test_duplicate_license_rolls_back_the_new_employee(self):
        self.connection.fail_table = "medicos"
        with self.assertRaisesRegex(ServiceError, "Ya existe"):
            create_doctor(self.service, self.values)
        self.assertEqual(self.connection.saved, [])
        self.assertEqual(self.connection.pending, [])
        self.connection.commit.assert_not_called()
        self.connection.rollback.assert_called_once()

    def test_missing_specialty_rolls_back_all_three_parts(self):
        self.connection.fail_table = "medico_especialidad"
        self.connection.fail_code = 1452
        with self.assertRaises(ServiceError):
            create_doctor(self.service, self.values)
        self.assertEqual(self.connection.saved, [])
        self.assertEqual(self.connection.pending, [])
        self.connection.commit.assert_not_called()
        self.connection.rollback.assert_called_once()

    def test_invalid_data_is_rejected_before_any_connection(self):
        for changes in ({"puesto": "FARMACIA"}, {"activo": 0}, {"cedula_profesional": ""},
                        {"especialidad_id": "1 OR 1=1"}, {"especialidad_id": 0},
                        {"fecha_contratacion": "2026-11-06"}, {"password_hash": "texto"}):
            with self.subTest(changes=changes), self.assertRaises(ServiceError):
                create_doctor(self.service, dict(self.values, **changes))
        self.connect.assert_not_called()

    def test_optional_metadata_date_uses_the_existing_validator(self):
        self.service._metadata["personal"].append(metadata_field("fecha_contratacion", "date"))
        create_doctor(self.service, dict(self.values, fecha_contratacion="2026-11-06"))
        self.assertEqual(self.connection.saved[0][1]["fecha_contratacion"], date(2026, 11, 6))


class DoctorDirectoryTests(TestCase):
    def setUp(self):
        self.service = HospitalService(Settings())
        self.connection = MagicMock()
        self.cursor = MagicMock()
        self.connection.cursor.return_value.__enter__.return_value = self.cursor
        self.connection_patch = patch.object(self.service, "_connection")
        self.open_connection = self.connection_patch.start()
        self.addCleanup(self.connection_patch.stop)
        self.open_connection.return_value.__enter__.return_value = self.connection
        self.cursor.fetchone.return_value = {"total": 18}
        self.cursor.fetchall.return_value = [{"medico_id": 4, "nombre_completo": "Elena García"}]

    def test_names_specialties_state_and_totals_use_a_read_only_snapshot(self):
        result = doctor_directory(self.service, search="%_' OR 1=1", active=0, limit=1, offset=2)
        self.assertEqual(result["columns"], list(DOCTOR_COLUMNS))
        self.assertEqual((result["total"], result["limit"], result["offset"]), (18, 1, 2))
        calls = self.cursor.execute.call_args_list
        self.assertEqual(calls[0].args[0], "START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        query, params = calls[-1].args
        self.assertNotIn("%_' OR 1=1", query)
        self.assertEqual(params, (0, "%_' OR 1=1", 1, 2))
        self.assertIn("GROUP_CONCAT", query)
        self.assertIn("nombre_completo", query)
        self.assertTrue(all(call.args[0].startswith(("SELECT ", "START TRANSACTION ")) for call in calls))
        self.connection.rollback.assert_called_once()
        self.connection.commit.assert_not_called()

    def test_invalid_filters_never_contact_the_server(self):
        for kwargs in ({"active": "ACTIVO"}, {"active": 1.0}, {"active": 2}, {"search": None},
                       {"search": "x" * 201}, {"limit": True}, {"limit": 0}, {"offset": 1.5}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ServiceError):
                doctor_directory(self.service, **kwargs)
        self.open_connection.assert_not_called()

    def test_no_name_or_state_is_required_to_list_the_directory(self):
        result = doctor_directory(self.service)
        query, params = self.cursor.execute.call_args_list[-1].args
        self.assertNotIn(" WHERE ", query)
        self.assertEqual(params, (200, 0))
        self.assertEqual(result["rows"][0]["medico_id"], 4)


if __name__ == "__main__":
    main()
