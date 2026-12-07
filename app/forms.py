import re
import unicodedata

from flask_wtf import FlaskForm
from wtforms import BooleanField, PasswordField, SelectField, StringField, TextAreaField
from wtforms.fields import SelectChoice
from wtforms.validators import DataRequired, EqualTo, Length as WTLength, Optional, Regexp, ValidationError

from .models import Role


def trimmed(value):
    return value.strip() if value else value


def normalized(value):
    return value.strip().lower() if value else value


required = DataRequired("Completa este campo.")


def Length(min=-1, max=-1, message=None):
    if message is None:
        message = (f"Escribe entre {min} y {max} caracteres." if min >= 0
                   else f"Usa como máximo {max} caracteres.")
    return WTLength(min=min, max=max, message=message)


def personal_name(_form, field):
    parts = re.split(r"[ '\u2019\u2010\u2011-]", field.data)
    if any(not part or not unicodedata.category(part[0]).startswith("L") or
           any(unicodedata.category(char)[0] not in "LM" for char in part) for part in parts):
        raise ValidationError("Usa letras, espacios, guiones o apóstrofos entre palabras.")


def username_format(form, field):
    if field.data != getattr(form, "original_username", None) and not re.fullmatch(r"[a-z0-9_.-]{4,30}", field.data):
        raise ValidationError("Usa de 4 a 30 letras sin tildes, números, puntos, guiones o guiones bajos.")


EMAIL_ATOM = r"[a-zA-Z0-9!#$%&'*+\/=?^_`\{\|\}~\-]+"
EMAIL_HOST = r"[a-zA-Z0-9](?:[a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?"
EMAIL_PATTERN = rf"(?=[^@]{{1,64}}@){EMAIL_ATOM}(?:\.{EMAIL_ATOM})*@{EMAIL_HOST}(?:\.{EMAIL_HOST})+"


def email_format(_form, field):
    if not re.fullmatch(EMAIL_PATTERN, field.data):
        raise ValidationError("Ingresa un correo electrónico válido.")


NAME_HINTS = {"pattern": r"\p{L}[\p{L}\p{M}]*(?:[ '’‐‑\-]\p{L}[\p{L}\p{M}]*)*",
              "title": "Usa letras, espacios, guiones o apóstrofos entre palabras."}
password_rules = [required, Length(min=12, max=128, message="Usa entre 12 y 128 caracteres.")]


class EmailForm(FlaskForm):
    email = StringField("Correo electrónico", filters=[normalized], validators=[
        required, Length(max=254),
        email_format,
    ], render_kw={"type": "email", "autocomplete": "email"})


class LoginForm(EmailForm):
    password = PasswordField("Contraseña", validators=[required, Length(max=128)],
                             render_kw={"autocomplete": "current-password"})


class ProfileForm(EmailForm):
    nombres = StringField("Nombres", filters=[trimmed], validators=[required, Length(min=2, max=60), personal_name],
                          render_kw={**NAME_HINTS, "autocomplete": "given-name"})
    apellidos = StringField("Apellidos", filters=[trimmed], validators=[required, Length(min=2, max=80), personal_name],
                            render_kw={**NAME_HINTS, "autocomplete": "family-name"})
    celular = StringField("Celular", description="Opcional. Nueve dígitos, comenzando por 9.", validators=[
        Optional(strip_whitespace=False), Length(min=9, max=9),
        Regexp(r"9[0-9]{8}\Z", message="Ingresa nueve dígitos y comienza por 9."),
    ], render_kw={"inputmode": "numeric", "pattern": "9[0-9]{8}", "autocomplete": "tel-national"})


class DniForm(FlaskForm):
    dni = StringField("DNI", description="Ocho dígitos. Solo se registra una vez.", validators=[
        required, Length(min=8, max=8), Regexp(r"[0-9]{8}\Z", message="Ingresa ocho dígitos del 0 al 9."),
    ], render_kw={"inputmode": "numeric", "pattern": "[0-9]{8}"})


class AccountForm(ProfileForm, DniForm):
    username = StringField("Nombre de usuario", filters=[normalized], validators=[required, username_format],
                           render_kw={"minlength": 4, "maxlength": 30, "pattern": r"[A-Za-z0-9_.\-]{4,30}"})


class PasswordForm(FlaskForm):
    password = PasswordField("Nueva contraseña", validators=password_rules,
                             render_kw={"autocomplete": "new-password"})
    confirm = PasswordField("Repite la contraseña", validators=[
        required, Length(min=12, max=128), EqualTo("password", message="Las contraseñas deben coincidir.")
    ], render_kw={"autocomplete": "new-password"})


class RegisterForm(AccountForm, PasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.email.render_kw = {**self.email.render_kw, "pattern": EMAIL_PATTERN}

    def validate_email(self, field):
        self.reject_whitespace(field)
        if field.raw_data and not field.raw_data[0].isascii():
            raise ValidationError("Ingresa un correo electrónico válido.")

    def validate_username(self, field):
        self.reject_whitespace(field)
        if field.raw_data and not field.raw_data[0].isascii():
            raise ValidationError("Usa letras de la A a la Z, números, puntos, guiones o guiones bajos.")

    @staticmethod
    def reject_whitespace(field):
        if field.raw_data and any(char.isspace() for char in field.raw_data[0]):
            raise ValidationError("Este campo no admite espacios.")

    def validate_nombres(self, field):
        self.validate_name_input(field)

    def validate_apellidos(self, field):
        self.validate_name_input(field)

    @staticmethod
    def validate_name_input(field):
        if field.raw_data and field.raw_data[0] != field.data:
            raise ValidationError("Quita los espacios o caracteres en blanco al principio y al final.")


class ChangePasswordForm(PasswordForm):
    current_password = PasswordField("Contraseña actual", validators=[required, Length(max=128)],
                                     render_kw={"autocomplete": "current-password"})


class AdminAccountForm(AccountForm):
    role = SelectField("Rol", choices=[SelectChoice(role.value, role.value.capitalize()) for role in Role],
                       default=Role.CIUDADANO.value)
    area_id = SelectField("Área municipal", coerce=int, default=0, validators=[Optional()])


class AdminCreateForm(AdminAccountForm, PasswordForm):
    pass


class AreaEditForm(FlaskForm):
    descripcion = TextAreaField("Descripción", filters=[trimmed], validators=[Length(max=500)])
    activo = BooleanField("Área activa", default=True)


class AreaCreateForm(AreaEditForm):
    nombre = StringField("Nombre del área", filters=[trimmed], validators=[required, Length(max=100)])

