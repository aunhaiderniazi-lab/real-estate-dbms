"""Integration regression tests. Requires a disposable MySQL/MariaDB server.

Run with DB_CLI=mysql (or mariadb); DB_HOST, DB_USER, MYSQL_PWD optional.
The test resets capital_property_db. Never point it at production.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATABASE = "capital_property_db"
CLI = os.environ.get("DB_CLI") or shutil.which("mysql") or shutil.which("mariadb")
HOST = os.environ.get("DB_HOST", "127.0.0.1")
USER = os.environ.get("DB_USER", "root")
SCHEMA = ROOT / "schema.sql"


def base_args(db: str | None = DATABASE) -> list[str]:
    if not CLI:
        raise RuntimeError("mysql/mariadb CLI not found; set DB_CLI")
    args = [CLI, "-h", HOST, "-u", USER, "-B", "-N", "--raw"]
    if db:
        args.append(db)
    return args


def run_sql(sql: str, *, check: bool = True, db: str | None = DATABASE) -> subprocess.CompletedProcess[str]:
    p = subprocess.run(base_args(db) + ["-e", sql], capture_output=True, text=True, timeout=30)
    if check and p.returncode:
        raise AssertionError(f"SQL failed:\n{sql}\nSTDOUT:\n{p.stdout}\nSTDERR:\n{p.stderr}")
    return p


def scalar(sql: str) -> str:
    output = run_sql(sql).stdout.strip()
    return output.splitlines()[0].split("\t")[0] if output else ""


def reset_database(schema_path: Path | None = None) -> None:
    schema_path = schema_path or SCHEMA
    p = subprocess.run(base_args(None), input=schema_path.read_text(encoding="utf-8-sig"), capture_output=True, text=True, timeout=30)
    if p.returncode:
        raise AssertionError(f"Schema reset failed:\n{p.stdout}\n{p.stderr}")


def setup_booking(amount_due: str = "2500.00", agreed_price: str = "10000.00", late_fee_pct: str = "1.00") -> None:
    run_sql(
        f"""
        INSERT INTO Agents (full_name, phone, email, commission_rate, hire_date)
        VALUES ('Regression Agent','0300-1111111','regression.agent@example.test',3.00,CURDATE());
        INSERT INTO Clients (cnic, full_name, phone, email, city)
        VALUES ('37405-1234567-1','Regression Client','0321-1111111','regression.client@example.test','Islamabad');
        INSERT INTO Properties (project_name, sector_block, plot_number, property_type, area_marla, total_price)
        VALUES ('Regression Estate','Block A','Plot-1','Residential Plot',10.00,{agreed_price});
        INSERT INTO Payment_Plans (plan_name, down_payment_pct, total_installments, interval_months, late_fee_pct)
        VALUES ('Regression Plan',25.00,4,3,{late_fee_pct});
        INSERT INTO Bookings (property_id, client_id, agent_id, plan_id, booking_date, agreed_price, remaining_balance)
        VALUES (1,1,1,1,CURDATE(),{agreed_price},{agreed_price});
        INSERT INTO Installments (booking_id, installment_no, due_date, amount_due, status)
        VALUES (1,1,CURDATE(),{amount_due},'Pending');
        """
    )


class RealEstateRegressionTests(unittest.TestCase):
    def test_late_fee_does_not_reduce_principal(self) -> None:
        reset_database()
        setup_booking(amount_due="2500.00")
        run_sql("UPDATE Installments SET due_date = DATE_SUB(CURDATE(), INTERVAL 10 DAY) WHERE installment_id = 1;")
        run_sql("CALL sp_RecordPayment(1, 2750.00, 'Cash', 'reg-late-fee');")
        self.assertEqual(Decimal(scalar("SELECT remaining_balance FROM Bookings WHERE booking_id=1;")), Decimal("7500.00"))
        self.assertEqual(Decimal(scalar("SELECT late_fee FROM Installments WHERE installment_id=1;")), Decimal("250.00"))
        self.assertEqual(Decimal(scalar("SELECT amount_paid FROM Payments WHERE installment_id=1;")), Decimal("2750.00"))
        self.assertEqual(scalar("SELECT status FROM Installments WHERE installment_id=1;"), "Paid")

    def test_overdue_view_total_matches_procedure(self) -> None:
        reset_database()
        setup_booking(amount_due="100.01", agreed_price="100.01")
        run_sql("UPDATE Installments SET due_date = DATE_SUB(CURDATE(), INTERVAL 50 DAY), late_fee=5.00 WHERE installment_id=1;")
        row = run_sql(
            """
            SELECT i.amount_due, v.estimated_late_fee, v.total_payable
            FROM vw_OverdueInstallments v
            JOIN Installments i ON i.booking_id=v.booking_id AND i.installment_no=v.installment_no
            WHERE v.booking_id=1 AND v.installment_no=1;
            """
        ).stdout.strip().split("\t")
        amount_due, estimated_late_fee, total_payable = map(Decimal, row)
        self.assertEqual(amount_due, Decimal("100.01"))
        self.assertEqual(estimated_late_fee, Decimal("50.01"))
        self.assertEqual(total_payable, Decimal("150.02"))
        run_sql("CALL sp_RecordPayment(1, 150.02, 'Cash', 'reg-overdue-view');")

    def test_overdue_view_excludes_cancelled(self) -> None:
        reset_database()
        setup_booking(amount_due="250.00", agreed_price="1000.00")
        run_sql("UPDATE Installments SET due_date=DATE_SUB(CURDATE(), INTERVAL 10 DAY) WHERE installment_id=1;")
        run_sql("UPDATE Bookings SET booking_status='Cancelled' WHERE booking_id=1;")
        self.assertEqual(scalar("SELECT COUNT(*) FROM vw_OverdueInstallments WHERE booking_id=1 AND installment_no=1;"), "0")

    def test_final_payment_triggers_and_commission(self) -> None:
        reset_database()
        setup_booking(amount_due="1000.00", agreed_price="1000.00")
        self.assertEqual(scalar("SELECT status FROM Properties WHERE property_id=1;"), "Booked")
        self.assertEqual(scalar("SELECT COUNT(*) FROM Audit_Logs WHERE action_type='INSERT';"), "1")
        run_sql("UPDATE Properties SET total_price=1200.00 WHERE property_id=1;")
        self.assertEqual(scalar("SELECT COUNT(*) FROM Audit_Logs WHERE action_type='PRICE_CHANGE';"), "1")
        run_sql("CALL sp_RecordPayment(1, 1000.00, 'Cash', 'reg-final');")
        self.assertEqual(scalar("SELECT booking_status FROM Bookings WHERE booking_id=1;"), "Completed")
        self.assertEqual(Decimal(scalar("SELECT remaining_balance FROM Bookings WHERE booking_id=1;")), Decimal("0"))
        self.assertEqual(scalar("SELECT status FROM Properties WHERE property_id=1;"), "Sold")
        commission = run_sql("SELECT total_deals,total_sales_volume,earned_commission FROM vw_AgentCommissionSummary WHERE agent_id=1;").stdout.strip().split("\t")
        self.assertEqual(commission, ["1", "1000.00", "30.00"])

    def test_cancel_trigger(self) -> None:
        reset_database()
        setup_booking(amount_due="250.00", agreed_price="1000.00")
        run_sql("UPDATE Bookings SET booking_status='Cancelled' WHERE booking_id=1;")
        self.assertEqual(scalar("SELECT status FROM Properties WHERE property_id=1;"), "Available")
        self.assertEqual(scalar("SELECT COUNT(*) FROM Audit_Logs WHERE action_type='CANCELLED';"), "1")

    def test_rejections_and_rollback(self) -> None:
        reset_database()
        setup_booking(amount_due="250.00", agreed_price="1000.00")
        run_sql("UPDATE Installments SET due_date=CURDATE() WHERE installment_id=1;")

        def assert_rejected(amount: str, message: str, ref: str) -> None:
            p = run_sql(f"CALL sp_RecordPayment(1, {amount}, 'Cash', '{ref}');", check=False)
            output = p.stdout + p.stderr
            self.assertNotEqual(p.returncode, 0)
            self.assertIn(message, output)
            self.assertEqual(scalar("SELECT COUNT(*) FROM Payments;"), "0")
            self.assertEqual(Decimal(scalar("SELECT remaining_balance FROM Bookings WHERE booking_id=1;")), Decimal("1000"))
            self.assertEqual(scalar("SELECT status FROM Installments WHERE installment_id=1;"), "Pending")
            self.assertEqual(Decimal(scalar("SELECT late_fee FROM Installments WHERE installment_id=1;")), Decimal("0"))

        assert_rejected("249.99", "Partial installment payment not permitted", "reg-partial")
        assert_rejected("250.01", "Overpayment is not permitted", "reg-overpay")
        p = run_sql("CALL sp_RecordPayment(999999, 250.00, 'Cash', 'reg-not-found');", check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("Installment not found", p.stdout + p.stderr)
        p = run_sql("CALL sp_RecordPayment(1, 250.00, 'PayPal', 'reg-method');", check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(scalar("SELECT COUNT(*) FROM Payments;"), "0")

        run_sql("CALL sp_RecordPayment(1, 250.00, 'Cash', 'reg-once');")
        p = run_sql("CALL sp_RecordPayment(1, 250.00, 'Cash', 'reg-twice');", check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("Installment already paid", p.stdout + p.stderr)
        self.assertEqual(scalar("SELECT COUNT(*) FROM Payments WHERE installment_id=1;"), "1")


def main() -> None:
    global CLI, SCHEMA
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schema", type=Path, default=SCHEMA, help="Schema SQL to load (database will be reset)")
    parser.add_argument("--db-cli", default=None, help="Path/name of mysql or mariadb CLI")
    args, unittest_args = parser.parse_known_args()
    if args.db_cli:
        CLI = args.db_cli
    SCHEMA = args.schema.resolve()
    unittest.main(argv=[__file__, *unittest_args], verbosity=1)


if __name__ == "__main__":
    main()
