# Real Estate Property & Installment Management System (3NF DBMS)

A MySQL database for managing real estate inventory, clients, sales agents and installment payment plans.

**Author:** Aun Haider Niazi, BS Information Engineering Technology, Foundation University Islamabad (FUSST)
**Target database:** MySQL 8.0+ or MariaDB 10.6+

![Regression tests against MariaDB](docs/screenshot.png)

## What it stores

- Properties (plots, shops, houses, apartments)
- Clients, sales agents and bookings
- Payment plans, installments and payments
- An audit log

## Design

The tables are designed to Third Normal Form (3NF). Client contact details live only in `Clients`, agent commission rates only in `Agents`, and payment plan rules only in `Payment_Plans`.

## Triggers

- `trg_after_booking_insert`: sets a property to `Booked` when a booking is added, and logs it.
- `trg_after_booking_status_update`: when `booking_status` changes to `Cancelled`, releases the property back to `Available`, and logs it.
- `trg_after_property_price_update`: logs `total_price` changes to the audit log.

## Stored procedure

- `sp_RecordPayment(installment_id, amount, method, reference_no)`: records a payment inside a transaction.
- **Payment methods:** `Bank Transfer`, `Cheque`, `Cash`, `Online`.
- **Exact payment required:** `amount_due + calculated_late_fee`. Partial payments and overpayments are rejected; an already-paid or nonexistent installment is rejected. Errors roll back all changes; `reference_no` must be unique; one receipt is allowed per installment.
- **Late fee formula:** `ROUND(GREATEST(0, DATEDIFF(CURDATE(), due_date)) * (amount_due * late_fee_pct / 100), 2)`. Late fee accrues per elapsed day from `due_date`; `Payment_Plans.late_fee_pct` supplies the percentage.
- **Balance accounting:** the payment receipt includes `amount_due + late_fee`, but `Bookings.remaining_balance` decreases only by `amount_due`. Late fee is not property principal.
- Marks the installment `Paid`, records its `late_fee`, and when `remaining_balance = 0`, marks the booking `Completed` and property `Sold`.

## Views

- `vw_AgentCommissionSummary`: non-cancelled deals, sales volume and commission per agent.
- `vw_OverdueInstallments`: unpaid installments past due date on `Active` bookings. `estimated_late_fee` is currently accrued late fee; `total_payable` is `amount_due + estimated_late_fee`. Output also includes `booking_id`, `client_name`, `phone`, `unit`, `installment_no`, `due_date`, and `days_overdue`.

## How to run

**Requirements:** MySQL 8.0+ or MariaDB 10.6+, plus a `mysql`/`mariadb` CLI. The database account needs permission to create/drop `capital_property_db`, create tables/views/triggers/procedures, and insert data.

> **Destructive reset:** `schema.sql` runs `DROP DATABASE IF EXISTS capital_property_db` and recreates it. Back up anything important. Run `schema.sql` first; `seed_and_queries.sql` then expects a fresh, empty database. The repository has no separate application server; these are SQL schema + seed/query scripts.

Clone the repository, then run from its root.

### Bash (Linux / macOS / Git Bash / WSL)

```bash
git clone https://github.com/aunhaiderniazi-lab/real-estate-dbms.git
cd real-estate-dbms

mysql -u root -p < schema.sql
mysql -u root -p < seed_and_queries.sql
```

### Windows PowerShell

```powershell
git clone https://github.com/aunhaiderniazi-lab/real-estate-dbms.git
Set-Location .\real-estate-dbms

Get-Content schema.sql -Raw | mysql -u root -p
Get-Content seed_and_queries.sql -Raw | mysql -u root -p
```

PowerShell cannot use `<` input redirection directly; piping file contents to the CLI is the PowerShell equivalent. On MariaDB, replace `mysql` with `mariadb`. `-p` prompts for a password; omit it if your account has no password. Use `-h 127.0.0.1` to select a TCP server.

### Windows cmd

```bat
git clone https://github.com/aunhaiderniazi-lab/real-estate-dbms.git
cd real-estate-dbms

mysql -u root -p < schema.sql
mysql -u root -p < seed_and_queries.sql
```

### Choose a database / server

```bash
mysql -h 127.0.0.1 -u your_user -p < schema.sql
mysql -h 127.0.0.1 -u your_user -p < seed_and_queries.sql
```

Use a dedicated account with the required privileges rather than root where possible. On MariaDB, `mariadb` can replace `mysql`. `schema.sql` names the `capital_property_db` database; no separate `USE` command is needed. The supplied `seed_and_queries.sql` uses `USE capital_property_db`.

## Automated regression checks

Python 3.10+; no third-party Python packages. Requires `mysql` or `mariadb` CLI + **disposable** MySQL/MariaDB server. Tests reset `capital_property_db`; **never run against production**.

```bash
DB_CLI=mysql python tests/test_dbms_regression.py
```

```powershell
$env:DB_CLI = "mysql"   # or "mariadb", or a full CLI path
python tests\test_dbms_regression.py
```

```bat
set DB_CLI=mysql
python tests\test_dbms_regression.py
```

Optional `DB_HOST` (default `127.0.0.1`), `DB_USER` (default `root`), `MYSQL_PWD`, `DB_CLI`; `--db-cli PATH`. `DB_CLI` is auto-detected if omitted. Coverage includes late-fee vs. principal accounting, `vw_OverdueInstallments`, cancelled bookings, final payment, all triggers tested, commission, rejection + rollback, and original symptom regression.

## License

MIT License. See [LICENSE.txt](./LICENSE.txt).
