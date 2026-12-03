# Double Auction Trading Engine

A web-based trading exchange that simulates a **batch double auction**, where participants submit buy bids or sell asks and the auction engine matches compatible orders to determine trades.

The project is being developed as part of an academic project using an Agile, Scrum-based development approach.

## Project Overview

The Double Auction Trading Engine allows participants to submit buy or sell orders during an auction period. Once the auction closes, the matching engine processes the submitted orders, identifies compatible buyers and sellers, and calculates the transaction price.

The system is designed to provide a simple and transparent trading environment with a web-based interface and a Python-based auction engine.

## Key Features

- Web-based trading interface
- Buy and sell order submission
- One-unit orders
- Batch auction matching
- Price-based order sorting
- Clearing-price calculation
- Matched and unmatched order results
- Validation to prevent duplicate participant submissions
- Automated auction closing planned for the five-minute auction window

## Auction Rules

The exchange follows a batch double auction mechanism.

1. Participants submit either a buy bid or a sell ask.
2. Each participant can submit only one order.
3. Each order represents one unit.
4. Orders cannot be edited or withdrawn after submission.
5. Buy orders are ranked from highest to lowest price.
6. Sell orders are ranked from lowest to highest price.
7. Compatible bids and asks are matched when the bid price is greater than or equal to the ask price.
8. Each participant can complete at most one trade.
9. The auction is intended to close after a five-minute submission window.

The transaction-price convention will be finalized and documented as part of the matching-engine implementation.

## Technology Stack

### Frontend
- React
- Vite
- JavaScript
- CSS

### Backend
- Python
- Auction matching logic
- REST API

### Testing
- Python `unittest`

### Planned Cloud Deployment
- AWS Lambda
- Amazon API Gateway
- Amazon DynamoDB
- Amazon SQS
- Amazon S3 and CloudFront
- Amazon CloudWatch

## Project Structure

```text
Trading engine/
├── Backend/
│   ├── __init__.py
│   ├── App.py
│   ├── auction.py
│   ├── models.py
│   └── requirements.txt
│
├── Frontend/
│   ├── public/
│   ├── src/
│   │   ├── App.jsx
│   │   ├── App.css
│   │   ├── index.css
│   │   └── main.jsx
│   ├── package.json
│   └── vite.config.js
│
├── Tests/
│   ├── __init__.py
│   └── test_auction.py
│
├── .gitignore
└── README.md
```

## Getting Started

### Prerequisites

- Python 3
- Node.js and npm
- Git

### Run the Frontend

Open a terminal in the project root and run:

```bash
cd Frontend
npm install
npm run dev
```

Open the local URL displayed in the terminal, usually:

```text
http://localhost:5173
```

### Run the Matching Engine Tests

From the project root:

```bash
python3 -m unittest discover -s Tests -v
```

The tests cover successful matching, equal bid and ask prices, cases where no trade is possible, duplicate participant submissions, and the one-trade-per-participant rule.

## Development Methodology

The project follows an Agile development methodology using the Scrum framework.

Development is divided into iterative stages, including frontend development, backend implementation, matching-engine development, testing, and cloud deployment.

Each stage aims to deliver a functional component that can be tested and integrated into the overall system.

## Project Status

The frontend prototype and core Python matching-engine logic have been developed.

Further development includes:

- Connecting the React frontend to the backend API
- Implementing persistent order storage
- Enforcing the five-minute auction window on the server
- Finalizing the transaction-price calculation
- Integrating AWS services
- End-to-end testing and deployment

## Contributors

Akshita Sharma

