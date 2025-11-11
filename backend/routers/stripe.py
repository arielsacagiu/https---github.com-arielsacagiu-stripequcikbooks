from fastapi import APIRouter, Request, HTTPException, BackgroundTasks
import stripe
import os

from backend.services import invoice_matching

router = APIRouter()

# Set Stripe API key from environment variable for SDK calls
stripe.api_key = os.getenv("STRIPE_API_KEY", "<your_stripe_secret_key>")

# Webhook endpoint to receive Stripe events
@router.post("/stripe")
async def stripe_webhook(request: Request, background_tasks: BackgroundTasks):
    payload = await request.body()
    sig_header = request.headers.get("stripe-signature")
    endpoint_secret = os.getenv("STRIPE_WEBHOOK_SECRET")  # Webhook signing secret from Stripe

    try:
        # Verify the event signature (to ensure it came from Stripe)
        event = stripe.Webhook.construct_event(
            payload, sig_header, endpoint_secret
        )
    except Exception as e:
        # Signature verification failed
        raise HTTPException(status_code=400, detail="Invalid Stripe signature")

    event_type = event["type"]
    data_object = event["data"]["object"]  # The event payload object (e.g., Charge, Payout)

    # Dispatch event to appropriate handler
    try:
        if event_type == "charge.succeeded" or event_type == "payment_intent.succeeded":
            # Process successful payment (charge)
            # Use a background task to handle heavy lifting asynchronously
            background_tasks.add_task(invoice_matching.process_charge, data_object)
        elif event_type == "charge.refunded" or event_type == "charge.refund.updated" or event_type == "charge.refund.created":
            # Process a refund event
            background_tasks.add_task(invoice_matching.process_refund, data_object)
        elif event_type == "payout.paid":
            # Process a payout (funds transferred to bank)
            background_tasks.add_task(invoice_matching.process_payout, data_object)
        else:
            # Ignore other events or handle as needed (e.g., failed payments, disputes)
            pass
    except Exception as e:
        # Log the error for debugging (could use logging framework)
        print(f"Error processing Stripe event {event_type}: {e}")
        # Optionally, rethrow or handle the error
        raise

    return {"status": "received"}
