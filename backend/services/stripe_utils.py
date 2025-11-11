"""
Utility functions for interacting with the Stripe API.
"""
import os
import stripe
from typing import Optional, Dict, Any, List
from datetime import datetime, timezone

# Initialize Stripe with API key from environment
stripe.api_key = os.getenv("STRIPE_API_KEY")

def get_balance_transaction(txn_id: str) -> Optional[Dict[str, Any]]:
    """
    Retrieve a Stripe balance transaction by ID.
    
    Args:
        txn_id: The Stripe balance transaction ID
        
    Returns:
        Optional[Dict]: The balance transaction object, or None if not found
    """
    try:
        return stripe.BalanceTransaction.retrieve(txn_id)
    except stripe.error.StripeError as e:
        print(f"Error fetching Stripe balance transaction {txn_id}: {str(e)}")
        return None

def get_charge(charge_id: str, expand: Optional[List[str]] = None) -> Optional[Dict[str, Any]]:
    """
    Retrieve a Stripe charge by ID.
    
    Args:
        charge_id: The Stripe charge ID
        expand: Optional list of related objects to expand
        
    Returns:
        Optional[Dict]: The charge object, or None if not found
    """
    try:
        params = {}
        if expand:
            params['expand'] = expand
        return stripe.Charge.retrieve(charge_id, **params)
    except stripe.error.StripeError as e:
        print(f"Error fetching Stripe charge {charge_id}: {str(e)}")
        return None

def get_refund(refund_id: str) -> Optional[Dict[str, Any]]:
    """
    Retrieve a Stripe refund by ID.
    
    Args:
        refund_id: The Stripe refund ID
        
    Returns:
        Optional[Dict]: The refund object, or None if not found
    """
    try:
        return stripe.Refund.retrieve(refund_id)
    except stripe.error.StripeError as e:
        print(f"Error fetching Stripe refund {refund_id}: {str(e)}")
        return None

def get_payout(payout_id: str) -> Optional[Dict[str, Any]]:
    """
    Retrieve a Stripe payout by ID.
    
    Args:
        payout_id: The Stripe payout ID
        
    Returns:
        Optional[Dict]: The payout object, or None if not found
    """
    try:
        return stripe.Payout.retrieve(payout_id)
    except stripe.error.StripeError as e:
        print(f"Error fetching Stripe payout {payout_id}: {str(e)}")
        return None

def list_charges(created_after: datetime, limit: int = 100) -> List[Dict[str, Any]]:
    """
    List charges created after a specific datetime.
    
    Args:
        created_after: Only return charges created after this datetime
        limit: Maximum number of charges to return (default: 100)
        
    Returns:
        List[Dict]: List of charge objects
    """
    try:
        return stripe.Charge.list(
            created={'gte': int(created_after.timestamp())},
            limit=min(limit, 100)  # Stripe's max limit is 100
        ).get('data', [])
    except stripe.error.StripeError as e:
        print(f"Error listing Stripe charges: {str(e)}")
        return []

def list_refunds(created_after: datetime, limit: int = 100) -> List[Dict[str, Any]]:
    """
    List refunds created after a specific datetime.
    
    Args:
        created_after: Only return refunds created after this datetime
        limit: Maximum number of refunds to return (default: 100)
        
    Returns:
        List[Dict]: List of refund objects
    """
    try:
        return stripe.Refund.list(
            created={'gte': int(created_after.timestamp())},
            limit=min(limit, 100)  # Stripe's max limit is 100
        ).get('data', [])
    except stripe.error.StripeError as e:
        print(f"Error listing Stripe refunds: {str(e)}")
        return []

def list_payouts(created_after: datetime, limit: int = 100) -> List[Dict[str, Any]]:
    """
    List payouts created after a specific datetime.
    
    Args:
        created_after: Only return payouts created after this datetime
        limit: Maximum number of payouts to return (default: 100)
        
    Returns:
        List[Dict]: List of payout objects
    """
    try:
        return stripe.Payout.list(
            created={'gte': int(created_after.timestamp())},
            status='paid',
            limit=min(limit, 100)  # Stripe's max limit is 100
        ).get('data', [])
    except stripe.error.StripeError as e:
        print(f"Error listing Stripe payouts: {str(e)}")
        return []

def get_customer(customer_id: str) -> Optional[Dict[str, Any]]:
    """
    Retrieve a Stripe customer by ID.
    
    Args:
        customer_id: The Stripe customer ID
        
    Returns:
        Optional[Dict]: The customer object, or None if not found
    """
    try:
        return stripe.Customer.retrieve(customer_id)
    except stripe.error.StripeError as e:
        print(f"Error fetching Stripe customer {customer_id}: {str(e)}")
        return None

def format_currency(amount: int, currency: str) -> str:
    """
    Format a Stripe amount (in cents) as a currency string.
    
    Args:
        amount: Amount in the smallest currency unit (e.g., cents)
        currency: 3-letter ISO currency code (e.g., 'usd')
        
    Returns:
        str: Formatted currency string (e.g., "$10.00")
    """
    # Convert cents to dollars
    amount_float = amount / 100.0
    
    # Basic formatting - in a real app, you might want to use a proper i18n library
    if currency.lower() == 'usd':
        return f"${amount_float:.2f}"
    elif currency.lower() == 'eur':
        return f"€{amount_float:,.2f}"
    elif currency.lower() == 'gbp':
        return f"£{amount_float:,.2f}"
    else:
        return f"{amount_float:,.2f} {currency.upper()}"
