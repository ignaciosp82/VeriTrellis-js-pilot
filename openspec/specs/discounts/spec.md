# Discounts

## Purpose

Ensure discounts do not increase the price.

## Requirements

### Requirement: DIS-001 Reject negative discounts

The discount function SHALL reject negative discounts.

#### Scenario: DIS-001-01 Reject a negative amount

- **GIVEN** a price of 100
- **WHEN** a discount of -10 is applied
- **THEN** the function throws a RangeError
