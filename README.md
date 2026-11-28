# Real Estate Property & Installment Management System (3NF DBMS)

A MySQL database for managing real estate inventory, clients, sales agents and installment payment plans.

**Author:** Aun Haider Niazi, BS Information Engineering Technology, Foundation University Islamabad (FUSST)
**Target database:** MySQL 8.0+ or MariaDB 10.6+

## What it stores

- Properties (plots, shops, houses, apartments)
- Clients, sales agents and bookings
- Payment plans, installments and payments
- An audit log

## Design

The tables are designed to Third Normal Form (3NF). Client contact details live only in `Clients`, agent commission rates only in `Agents`, and payment plan rules only in `Payment_Plans`.

## Triggers

- `trg_after_booking_insert`: sets a property to Booked when a booking is added, and logs it.
- `trg_after_property_price_update`: logs price changes to the audit log.

## Stored procedure

- `sp_RecordPayment`: records a payment inside a transaction. It rejects payments that do not cover the amount due and late fee, updates the installment and booking balance, and marks the booking and property as completed or sold when the balance reaches zero.

## Views

- `vw_AgentCommissionSummary`: deals, sales volume and commission per agent.
- `vw_OverdueInstallments`: unpaid installments past their due date.

## How to run

```bash
mysql -u root -p < schema.sql
mysql -u root -p < seed_and_queries.sql
```

## License

MIT License. See [LICENSE.txt](./LICENSE.txt).
