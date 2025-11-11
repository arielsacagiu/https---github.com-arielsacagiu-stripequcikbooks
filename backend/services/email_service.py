""
Email notification service for sending emails via SMTP.
"""
import smtplib
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import List, Optional, Dict, Any, Union
from pathlib import Path
from jinja2 import Environment, FileSystemLoader
import os

logger = logging.getLogger(__name__)

class EmailService:
    """Service for sending email notifications."""
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize the email service with SMTP configuration.
        
        Args:
            config: Dictionary containing SMTP configuration
                - host: SMTP server hostname
                - port: SMTP server port
                - username: SMTP username
                - password: SMTP password
                - from_email: Sender email address
                - use_tls: Whether to use TLS (default: True)
                - template_dir: Directory containing email templates (default: 'templates/emails')
        """
        self.host = config.get('host')
        self.port = config.get('port', 587)
        self.username = config.get('username')
        self.password = config.get('password')
        self.from_email = config.get('from_email')
        self.use_tls = config.get('use_tls', True)
        
        # Set up template environment
        template_dir = config.get('template_dir', os.path.join(os.path.dirname(__file__), '..', 'templates', 'emails'))
        self.template_env = Environment(
            loader=FileSystemLoader(template_dir),
            autoescape=True
        )
        
        # Test connection on initialization
        self._test_connection()
    
    def _test_connection(self):
        """Test the SMTP connection."""
        try:
            with self._get_smtp_connection() as server:
                if self.use_tls:
                    server.starttls()
                if self.username and self.password:
                    server.login(self.username, self.password)
            logger.info("SMTP connection test successful")
            return True
        except Exception as e:
            logger.error(f"SMTP connection test failed: {str(e)}")
            return False
    
    def _get_smtp_connection(self) -> smtplib.SMTP:
        """Get an SMTP connection."""
        return smtplib.SMTP(self.host, self.port, timeout=10)
    
    def _render_template(self, template_name: str, context: Dict[str, Any] = None) -> str:
        """
        Render an email template using Jinja2.
        
        Args:
            template_name: Name of the template file (without extension)
            context: Dictionary of template variables
            
        Returns:
            Rendered template as a string
        """
        if context is None:
            context = {}
            
        template = self.template_env.get_template(f"{template_name}.html")
        return template.render(**context)
    
    async def send_email(
        self,
        to_emails: Union[str, List[str]],
        subject: str,
        template_name: str = None,
        text_content: str = None,
        html_content: str = None,
        context: Dict[str, Any] = None,
        cc_emails: List[str] = None,
        bcc_emails: List[str] = None,
        reply_to: str = None,
        attachments: List[Dict[str, Any]] = None
    ) -> bool:
        """
        Send an email.
        
        Args:
            to_emails: Recipient email address(es)
            subject: Email subject
            template_name: Name of the template to use (without extension)
            text_content: Plain text content (alternative to template)
            html_content: HTML content (alternative to template)
            context: Template context variables
            cc_emails: CC recipient email addresses
            bcc_emails: BCC recipient email addresses
            reply_to: Reply-to email address
            attachments: List of attachments with 'filename' and 'content' keys
            
        Returns:
            True if email was sent successfully, False otherwise
        """
        if not any([template_name, text_content, html_content]):
            raise ValueError("Either template_name, text_content, or html_content must be provided")
        
        if isinstance(to_emails, str):
            to_emails = [to_emails]
        
        # Create message container
        msg = MIMEMultipart('alternative')
        msg['Subject'] = subject
        msg['From'] = self.from_email
        msg['To'] = ', '.join(to_emails)
        
        if cc_emails:
            msg['Cc'] = ', '.join(cc_emails)
        if bcc_emails:
            msg['Bcc'] = ', '.join(bcc_emails)
        if reply_to:
            msg['Reply-To'] = reply_to
        
        # Add email body
        if template_name:
            # Render template if provided
            html_content = self._render_template(template_name, context)
            text_content = text_content or ""  # Fallback to empty string if no text content provided
        
        # Attach text and HTML alternatives
        if text_content:
            msg.attach(MIMEText(text_content, 'plain'))
        if html_content:
            msg.attach(MIMEText(html_content, 'html'))
        
        # TODO: Handle attachments
        
        try:
            with self._get_smtp_connection() as server:
                if self.use_tls:
                    server.starttls()
                
                if self.username and self.password:
                    server.login(self.username, self.password)
                
                # Send the email
                server.send_message(msg)
                logger.info(f"Email sent to {', '.join(to_emails)}")
                return True
                
        except Exception as e:
            logger.error(f"Failed to send email: {str(e)}")
            return False
    
    async def send_notification(
        self,
        user_email: str,
        notification_type: str,
        context: Dict[str, Any] = None,
        **kwargs
    ) -> bool:
        """
        Send a notification email using a predefined template.
        
        Args:
            user_email: Recipient email address
            notification_type: Type of notification (maps to template name)
            context: Template context variables
            **kwargs: Additional arguments to pass to send_email
            
        Returns:
            True if email was sent successfully, False otherwise
        """
        if context is None:
            context = {}
        
        # Map notification types to subjects
        subject_map = {
            'welcome': 'Welcome to Stripe-QBO Sync',
            'sync_completed': 'Sync Completed Successfully',
            'sync_failed': 'Sync Failed',
            'account_connected': 'Account Connected',
            'account_disconnected': 'Account Disconnected',
            'password_reset': 'Password Reset Request',
            'exception_alert': 'Reconciliation Exception Alert'
        }
        
        subject = subject_map.get(notification_type, f"Notification: {notification_type}")
        
        return await self.send_email(
            to_emails=user_email,
            subject=subject,
            template_name=notification_type,
            context=context,
            **kwargs
        )

# Global email service instance
email_service = None

def init_email_service(config: Dict[str, Any]) -> EmailService:
    """Initialize the global email service."""
    global email_service
    email_service = EmailService(config)
    return email_service

def get_email_service() -> EmailService:
    """Get the global email service instance."""
    if email_service is None:
        raise RuntimeError("Email service not initialized. Call init_email_service() first.")
    return email_service
