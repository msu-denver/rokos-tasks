"""
File: forms.py
Description: Web form classes for player authentication and input collection.
Author(s): Tyler Black
"""

from flask_wtf import FlaskForm
from wtforms import PasswordField, StringField, SubmitField


class RegistrationForm(FlaskForm):
    """Registration form fields for account creation."""

    username = StringField("Username")
    password = PasswordField("Password")
    confirm = PasswordField("Confirm Password")
    submit = SubmitField("Register")


class LoginForm(FlaskForm):
    """Login form fields for player authentication."""

    username = StringField("Username")
    password = PasswordField("Password")
    submit = SubmitField("Log In")


class BudgetForm(FlaskForm):
    """Collect daily and total budget caps as submitted strings."""

    daily_usd = StringField("Daily cap (USD)")
    total_usd = StringField("Total cap (USD)")
