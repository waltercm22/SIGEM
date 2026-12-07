from flask_wtf import FlaskForm
from wtforms import BooleanField, PasswordField, SelectField, StringField, TextAreaField
from wtforms.fields import SelectChoice
from wtforms.validators import DataRequired, EqualTo, Length, Regexp

from .models import Role


def trimmed(value):
    return value.strip() if value else value


def normalized(value):
    return value.strip().lower() if value else value


required = DataRequired("Completa este campo.")
password_rules = [required, Length(min=12, max=128, message="Usa entre 12 y 128 caracteres.")]


class EmailForm(FlaskForm):
    email = StringField("Correo electrónico", filters=[normalized], validators=[
        required, Length(max=254),
        Regexp(r"[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+\Z", message="Ingresa un correo válido."),
    ], render_kw={"type": "email", "autocomplete": "email"})


class LoginForm(EmailForm):
    password = PasswordField("Contraseña", validators=[required, Length(max=128)],
                             render_kw={"autocomplete": "current-password"})


class ProfileForm(EmailForm):
    nombres = StringField("Nombres", filters=[trimmed], validators=[required, Length(max=80)])
    apellidos = StringField("Apellidos", filters=[trimmed], validators=[required, Length(max=80)])


class AccountForm(ProfileForm):
    username = StringField("Nombre de usuario", filters=[normalized], validators=[
        required, Regexp(r"[a-z0-9_.-]{3,80}\Z",
                         message="Usa de 3 a 80 letras sin tildes, números, puntos, guiones o guiones bajos."),
    ])


class PasswordForm(FlaskForm):
    password = PasswordField("Nueva contraseña", validators=password_rules,
                             render_kw={"autocomplete": "new-password"})
    confirm = PasswordField("Repite la contraseña", validators=[
        required, EqualTo("password", message="Las contraseñas deben coincidir.")
    ], render_kw={"autocomplete": "new-password"})


class RegisterForm(AccountForm, PasswordForm):
    pass


class ChangePasswordForm(PasswordForm):
    current_password = PasswordField("Contraseña actual", validators=[required, Length(max=128)],
                                     render_kw={"autocomplete": "current-password"})


class AdminAccountForm(AccountForm):
    role = SelectField("Rol", choices=[SelectChoice(role.value, role.value.capitalize()) for role in Role],
                       default=Role.CIUDADANO.value)
    area_id = SelectField("Área municipal", coerce=int, default=0)


class AdminCreateForm(AdminAccountForm, PasswordForm):
    pass


class AreaEditForm(FlaskForm):
    descripcion = TextAreaField("Descripción", filters=[trimmed], validators=[Length(max=500)])
    activo = BooleanField("Área activa", default=True)


class AreaCreateForm(AreaEditForm):
    nombre = StringField("Nombre del área", filters=[trimmed], validators=[required, Length(max=120)])

