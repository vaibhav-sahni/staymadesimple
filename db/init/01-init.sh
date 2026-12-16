#!/bin/bash
set -e
PSQL="psql -v ON_ERROR_STOP=1 -U $POSTGRES_USER"
$PSQL -d postgres -c "CREATE DATABASE rental_db;"
awk '/SECTION B - RENTAL DB/{f=1} !f' /sql/V4_schema_with_customers.sql | $PSQL -d auth_db
awk '/SECTION B - RENTAL DB/{f=1} f' /sql/V4_schema_with_customers.sql | $PSQL -d rental_db
$PSQL -d postgres -f /sql/V4_seed_data.sql