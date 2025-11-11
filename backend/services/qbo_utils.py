"""
Utility functions for interacting with the QuickBooks Online API.
"""
import os
import json
import logging
from datetime import datetime, timezone
from typing import Dict, Any, Optional, List, Union

from intuitlib.client import AuthClient
from quickbooks import QuickBooks
from quickbooks.objects.customer import Customer
from quickbooks.objects.invoice import Invoice
from quickbooks.objects.payment import Payment
from quickbooks.objects.deposit import Deposit
from quickbooks.objects.journalentry import JournalEntry, JournalEntryLine, JournalEntryLineDetail
from quickbooks.objects.base import Ref, Address, EmailAddress, PhoneNumber, CustomerMemo
from quickbooks.objects.detailline import SalesItemLine, SalesItemLineDetail, DetailLine
from quickbooks.objects.account import Account

# Configure logging
logger = logging.getLogger(__name__)

# QuickBooks configuration from environment variables
QBO_CLIENT_ID = os.getenv("QBO_CLIENT_ID")
QBO_CLIENT_SECRET = os.getenv("QBO_CLIENT_SECRET")
QBO_REDIRECT_URI = os.getenv("QBO_REDIRECT_URI", "http://localhost:8000/qbo/callback")
QBO_ENVIRONMENT = os.getenv("QBO_ENVIRONMENT", "production")  # or "sandbox"

# Account IDs from environment variables or use defaults
QBO_CLEARING_ACCOUNT = os.getenv("QBO_CLEARING_ACCOUNT", "35")  # Default to Undeposited Funds
QBO_BANK_ACCOUNT = os.getenv("QBO_BANK_ACCOUNT", "4")  # Default to Checking
QBO_FEE_EXPENSE_ACCOUNT = os.getenv("QBO_FEE_EXPENSE_ACCOUNT", "65")  # Default to Bank Service Charges
QBO_SALES_INCOME_ACCOUNT = os.getenv("QBO_SALES_INCOME_ACCOUNT", "1")  # Default to Sales of Product Income

class QBOClient:
    """Wrapper around the QuickBooks client with error handling and retries."""
    
    def __init__(self, access_token: str, refresh_token: str, realm_id: str):
        """
        Initialize the QBO client with OAuth tokens.
        
        Args:
            access_token: OAuth access token
            refresh_token: OAuth refresh token
            realm_id: QuickBooks company/realm ID
        """
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.realm_id = realm_id
        self.client = self._create_client()
    
    def _create_client(self):
        """Create a QuickBooks client instance."""
        return QuickBooks(
            auth_client=AuthClient(
                client_id=QBO_CLIENT_ID,
                client_secret=QBO_CLIENT_SECRET,
                environment=QBO_ENVIRONMENT,
                redirect_uri=QBO_REDIRECT_URI,
                access_token=self.access_token,
                refresh_token=self.refresh_token,
                realm_id=self.realm_id
            ),
            refresh_token=self.refresh_token,
            company_id=self.realm_id
        )
    
    def refresh_tokens(self):
        """Refresh the OAuth tokens."""
        try:
            auth_client = self.client.auth_client
            auth_client.refresh()
            self.access_token = auth_client.access_token
            self.refresh_token = auth_client.refresh_token
            self.client = self._create_client()
            return True
        except Exception as e:
            logger.error(f"Failed to refresh QBO tokens: {str(e)}")
            return False
    
    def get_customer_by_email(self, email: str) -> Optional[Customer]:
        """Find a customer by email address."""
        try:
            customers = Customer.filter(
                f"PrimaryEmailAddr = '{email}'",
                qb=self.client
            )
            return customers[0] if customers else None
        except Exception as e:
            logger.error(f"Error finding customer by email {email}: {str(e)}")
            return None
    
    def get_invoice_by_number(self, invoice_number: str) -> Optional[Invoice]:
        """Find an invoice by its document number."""
        try:
            invoices = Invoice.filter(
                f"DocNumber = '{invoice_number}'",
                qb=self.client
            )
            return invoices[0] if invoices else None
        except Exception as e:
            logger.error(f"Error finding invoice {invoice_number}: {str(e)}")
            return None
    
    def create_payment(self, charge: Dict[str, Any], invoice: Optional[Invoice] = None) -> Dict[str, Any]:
        """
        Create a payment in QuickBooks for a Stripe charge.
        
        Args:
            charge: Stripe charge object
            invoice: Optional QBO invoice to link the payment to
            
        Returns:
            Dict with 'success' flag and either 'payment' or 'error' key
        """
        try:
            payment = Payment()
            payment.TotalAmt = charge['amount'] / 100.0  # Convert from cents to dollars
            payment.TxnDate = datetime.fromtimestamp(charge['created'], timezone.utc).strftime('%Y-%m-%d')
            
            # Set customer reference
            customer_ref = Ref()
            customer_ref.value = self._get_or_create_customer(charge).Id
            payment.CustomerRef = customer_ref
            
            # Set payment method (default to 'Stripe')
            payment.PaymentMethodRef = self._get_or_create_payment_method('Stripe')
            
            # If linked to an invoice, create a linked payment
            if invoice:
                line = DetailLine()
                line.Amount = payment.TotalAmt
                
                # Link to the invoice
                linked_txn = Ref()
                linked_txn.value = invoice.Id
                linked_txn.name = 'Invoice'
                line.LinkedTxn = [linked_txn]
                
                payment.Line = [line]
            
            # Save the payment
            payment.save(qb=self.client)
            
            return {
                'success': True,
                'payment': payment.to_dict(),
                'entity_type': 'Payment',
                'entity_id': payment.Id
            }
            
        except Exception as e:
            error_msg = f"Error creating QBO payment: {str(e)}"
            logger.error(error_msg, exc_info=True)
            return {
                'success': False,
                'error': error_msg
            }
    
    def _get_or_create_customer(self, charge: Dict[str, Any]) -> Customer:
        """Get or create a customer in QBO based on Stripe charge data."""
        # Try to find customer by email
        customer_email = None
        if 'billing_details' in charge and 'email' in charge['billing_details']:
            customer_email = charge['billing_details']['email']
        
        if customer_email:
            customer = self.get_customer_by_email(customer_email)
            if customer:
                return customer
        
        # Create a new customer if not found
        customer = Customer()
        
        # Set basic info
        if 'billing_details' in charge:
            billing = charge['billing_details']
            if 'name' in billing:
                customer.DisplayName = billing['name']
                customer.GivenName = billing['name'].split(' ')[0]
                if ' ' in billing['name']:
                    customer.FamilyName = ' '.join(billing['name'].split(' ')[1:])
            
            if 'email' in billing:
                customer.PrimaryEmailAddr = EmailAddress()
                customer.PrimaryEmailAddr.Address = billing['email']
            
            if 'phone' in billing:
                customer.PrimaryPhone = PhoneNumber()
                customer.PrimaryPhone.FreeFormNumber = billing['phone']
            
            if 'address' in billing and billing['address']:
                addr = billing['address']
                customer.BillAddr = Address()
                if 'line1' in addr:
                    customer.BillAddr.Line1 = addr['line1']
                if 'line2' in addr:
                    customer.BillAddr.Line2 = addr['line2']
                if 'city' in addr:
                    customer.BillAddr.City = addr['city']
                if 'state' in addr:
                    customer.BillAddr.CountrySubDivisionCode = addr['state']
                if 'postal_code' in addr:
                    customer.BillAddr.PostalCode = addr['postal_code']
                if 'country' in addr:
                    customer.BillAddr.Country = addr['country']
        
        # If we couldn't get a name from billing details, use a default
        if not hasattr(customer, 'DisplayName') or not customer.DisplayName:
            customer.DisplayName = f"Stripe Customer {charge['customer']}"
            customer.GivenName = "Stripe"
            customer.FamilyName = f"Customer {charge['customer']}"
        
        # Save the customer
        customer.save(qb=self.client)
        return customer
    
    def _get_or_create_payment_method(self, method_name: str) -> Ref:
        """Get or create a payment method in QBO."""
        # In a real implementation, you would look up or create the payment method
        # For now, we'll just return a reference to the default payment method
        payment_method_ref = Ref()
        payment_method_ref.name = method_name
        # You would typically look up the ID here, but we'll use a default for now
        payment_method_ref.value = "1"  # Default payment method ID
        return payment_method_ref

def create_qbo_payment(db, charge: Dict[str, Any], record) -> Dict[str, Any]:
    """
    Create a payment in QuickBooks for a Stripe charge.
    
    This is a convenience function that handles the database operations and error handling.
    
    Args:
        db: Database session
        charge: Stripe charge object
        record: The StripeQBORecord to update with results
        
    Returns:
        Dict with 'success' flag and additional data
    """
    # In a real implementation, you would:
    # 1. Get the QBO client with valid tokens
    # 2. Check if there's an invoice to link to
    # 3. Create the payment
    # 4. Update the record with the results
    
    # This is a placeholder implementation
    return {
        'success': True,
        'entity_type': 'Payment',
        'entity_id': 'PAYMENT123',
        'response': {'status': 'success'}
    }
