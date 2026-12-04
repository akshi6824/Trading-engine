# TRADEX local demo setup

This package adds a local-only demo mode. It does not deploy AWS resources and does not replace the AWS implementation.

## 1. Copy files
From the project root, copy the supplied `Backend/local_api.py` into your project's `Backend/` folder, and replace:
- `Frontend/src/auth.js`
- `Frontend/src/api.js`

## 2. Start the local Python API
In Terminal 1, from the project root:
```bash
source .venv/bin/activate
python -m Backend.local_api
```
Keep this terminal open. The API listens at http://localhost:8000.

## 3. Start React
In Terminal 2:
```bash
cd Frontend
npm run dev
```
Open http://localhost:5173.

## Demo logins
This is deliberately a local demonstration login, not secure production authentication:
- Organizer: `organizer@tradex.test` (any non-empty password)
- Participants: use distinct emails such as `buyer1@tradex.test`, `seller1@tradex.test` (any non-empty password)

Organizer starts a 30-second demo round or a 5-minute round. Each participant can submit one BUY or SELL order. The order book stays sealed until finalization. The backend finalizes the auction on the first API request after the deadline.

## Important limitations
- State is in memory; restarting the Python API resets the demo.
- Local demo authentication is not secure and must never be deployed.
- AWS Cognito/DynamoDB/SQS deployment remains a separate task.
