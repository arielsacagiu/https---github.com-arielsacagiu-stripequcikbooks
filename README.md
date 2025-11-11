# Stripe-QBO SaaS

A SaaS application for syncing Stripe payments with QuickBooks Online.

## Setup

1. Copy `.env.template` to `.env` and fill in your API keys.
2. Run `cd deploy && docker-compose up --build`.
3. Add `127.0.0.1 app.localhost api.localhost` to your `/etc/hosts`.
4. Visit `http://app.localhost` to sign up and start using the app.

## Features

- User authentication and multi-tenancy
- Stripe webhook integration
- QuickBooks OAuth connection
- Automated invoice matching and sync
- Exception handling and reporting
- Scheduled sync jobs

## Development

- Backend: FastAPI, SQLAlchemy, PostgreSQL
- Frontend: React, TypeScript, Tailwind CSS
- Deployment: Docker, Traefik

## Next Steps

- Add Stripe Connect for multi-account support
- Enhance exception resolution UI with manual matching
- Add more reporting features and analytics
- Implement refunds and disputes handling
