"""Only verified physicians can ever sign in."""

from __future__ import annotations

import pytest
from werkzeug.datastructures import MultiDict

from app.auth.forms import RegistrationForm
from app.security.doctor_verification import (
    ALLOWED_TRANSITIONS,
    LICENSING_AUTHORITIES,
    AccountStatus,
    Actor,
    TransitionError,
    can_sign_in,
    lanr_check_digit,
    mask_licence,
    require_transition,
    sign_in_denial_message,
    validate_lanr,
    validate_licence,
)
from app.security.validators import ValidationError

# Fictional numbers with a correct check digit (computed, not copied from any register).
VALID_LANRS = ["123456601", "314159303", "271828301"]


def _lanr(first_six: str, group: str = "01") -> str:
    return first_six + str(lanr_check_digit(first_six)) + group


def test_check_digit_algorithm():
    # 1*4 + 2*9 + 3*4 + 4*9 + 5*4 + 6*9 = 144 -> (10 - 4) % 10 = 6
    assert lanr_check_digit("123456") == 6
    # sum ending in 0 -> check digit 0, not 10
    assert lanr_check_digit("000000") == 0
    for number in VALID_LANRS:
        assert lanr_check_digit(number[:6]) == int(number[6])


@pytest.mark.parametrize("number", VALID_LANRS + ["123 456 601", "123-456-601"])
def test_valid_lanr_accepted_and_normalised(number):
    assert validate_lanr(number) == number.replace(" ", "").replace("-", "")


@pytest.mark.parametrize(
    "number",
    [
        "123456701",        # wrong check digit
        "12345660",         # 8 digits
        "1234566010",       # 10 digits
        "12345660A",        # letter
        "",                 # empty
        "999999900",        # billing placeholder
        _lanr("555555"),    # emergency-service placeholder
        _lanr("000000"),
        "<script>1</script>",
        "123456601' OR 1=1",
        None,
        123456601,
    ],
)
def test_invalid_or_placeholder_lanr_rejected(number):
    with pytest.raises(ValidationError):
        validate_lanr(number)


def test_licence_requires_known_chamber():
    for bad in ("", "atlantis", None, "bayern; DROP TABLE users"):
        with pytest.raises(ValidationError):
            validate_licence(bad, VALID_LANRS[0])
    claim = validate_licence("bayern", VALID_LANRS[0])
    assert claim.authority == "bayern" and claim.number == VALID_LANRS[0]
    assert claim.requires_operator_review is True  # a valid format is never proof of identity


def test_foreign_licences_go_to_manual_review():
    claim = validate_licence("other", " gmc-7654321 ")
    assert claim.number == "GMC-7654321" and claim.requires_operator_review
    for bad in ("ab", "x" * 40, "<b>1234</b>", "1" * 31, None):
        with pytest.raises(ValidationError):
            validate_licence("other", bad)


def test_all_seventeen_german_chambers_plus_other():
    assert len(LICENSING_AUTHORITIES) == 18 and "other" in LICENSING_AUTHORITIES


def test_licence_is_masked():
    assert mask_licence("123456601") == "••••••601"
    assert mask_licence("ab") == "••"


# ------------------------------------------------------------ account status gate

@pytest.mark.parametrize("status", ["pending_email", "pending_verification", "rejected", "suspended", "", None, "ACTIVE", "admin", 1])
def test_only_active_accounts_can_sign_in(status):
    assert can_sign_in(status) is False
    assert sign_in_denial_message(status)


def test_active_account_can_sign_in():
    assert can_sign_in("active") and can_sign_in(AccountStatus.ACTIVE)
    assert sign_in_denial_message("active") is None


def test_pending_message_explains_verification():
    assert "verified" in sign_in_denial_message("pending_verification")


def test_only_operator_can_approve_reject_suspend():
    for (current, new), actor in ALLOWED_TRANSITIONS.items():
        require_transition(current, new, actor)  # the defined path works
        other = Actor.SYSTEM if actor is Actor.OPERATOR else Actor.OPERATOR
        with pytest.raises(TransitionError):
            require_transition(current, new, other)


@pytest.mark.parametrize(
    "current,new",
    [
        ("pending_email", "active"),         # skipping licence verification
        ("pending_verification", "pending_verification"),
        ("rejected", "active"),              # a rejected claim cannot be revived
        ("rejected", "pending_verification"),
        ("suspended", "pending_verification"),
        ("active", "pending_email"),
    ],
)
def test_shortcuts_are_impossible(current, new):
    for actor in Actor:
        with pytest.raises(TransitionError):
            require_transition(current, new, actor)


def test_no_web_route_can_change_account_status(app):
    """Approval is CLI-only: no registered endpoint mentions approval/verification."""
    names = {rule.endpoint for rule in app.url_map.iter_rules()}
    assert not any(word in name for name in names for word in ("approve", "verify", "activate", "admin"))


# ------------------------------------------------------------ registration form

def _form_data(**overrides):
    data = {
        "full_name": "Dr. Test Example",
        "username": "dr.example",
        "email": "doctor@example.org",
        "specialty": "cardiology",
        "password": "correct horse battery staple",
        "confirm_password": "correct horse battery staple",
        "synthetic_only": "y",
        "licence_authority": "hessen",
        "licence_number": "123 456 601",
        "licence_attestation": "y",
    }
    data.update(overrides)
    return MultiDict(data)


def test_registration_form_accepts_valid_licence(app):
    with app.test_request_context():
        form = RegistrationForm(formdata=_form_data(), meta={"csrf": False})
        assert form.validate(), form.errors
        assert form.licence_number.data == "123456601"


@pytest.mark.parametrize(
    "overrides,field",
    [
        ({"licence_number": "123456701"}, "licence_number"),
        ({"licence_number": ""}, "licence_number"),
        ({"licence_authority": ""}, "licence_authority"),
        ({"licence_authority": "atlantis"}, "licence_authority"),
        ({"licence_attestation": ""}, "licence_attestation"),
    ],
)
def test_registration_form_rejects_missing_or_fake_licence(app, overrides, field):
    with app.test_request_context():
        form = RegistrationForm(formdata=_form_data(**overrides), meta={"csrf": False})
        assert not form.validate()
        assert field in form.errors


def test_register_page_shows_verification_step(client):
    html = client.get("/register").get_data(as_text=True)
    assert "Professional verification" in html
    assert "stays locked until your licence is verified" in html
    assert 'name="licence_number"' in html and 'name="licence_authority"' in html
    assert 'name="licence_attestation"' in html
    assert "Landesärztekammer Hessen" in html
    assert 'autocomplete="off"' in html


# ------------------------------------------------------------ demo licence (development only)

from app.config import ConfigurationError  # noqa: E402
from app.security.doctor_verification import DEMO_AUTHORITY, DEMO_LICENCE_NUMBER  # noqa: E402


def test_demo_licence_is_refused_unless_explicitly_allowed():
    for authority in (DEMO_AUTHORITY, "other", "bayern"):
        with pytest.raises(ValidationError):
            validate_licence(authority, DEMO_LICENCE_NUMBER)


def test_demo_licence_accepted_when_allowed_but_still_needs_approval():
    claim = validate_licence(DEMO_AUTHORITY, " aura-demo-0001 ", allow_demo=True)
    assert claim.number == DEMO_LICENCE_NUMBER
    assert claim.is_demo is True
    assert claim.requires_operator_review is True  # skips the format check, never approval


@pytest.mark.parametrize("number", ["AURA-DEMO-0002", "123456601", "", None, "AURA-DEMO-0001x"])
def test_only_the_one_demo_number_is_accepted(number):
    with pytest.raises(ValidationError):
        validate_licence(DEMO_AUTHORITY, number, allow_demo=True)


def test_real_licences_are_never_marked_demo():
    assert validate_licence("bayern", VALID_LANRS[0], allow_demo=True).is_demo is False


def test_demo_licence_defaults(make_app):
    assert make_app("testing").config["AURA_DEMO_LICENCE_ENABLED"] is False
    assert make_app("assessment").config["AURA_DEMO_LICENCE_ENABLED"] is False
    assert make_app("development").config["AURA_DEMO_LICENCE_ENABLED"] is True


def test_assessment_refuses_to_start_with_demo_licence(make_app):
    with pytest.raises(ConfigurationError):
        make_app("assessment", AURA_DEMO_LICENCE_ENABLED=True)


def test_demo_option_only_on_development_register_page(make_app):
    dev = make_app("development").test_client().get("/register").get_data(as_text=True)
    assert f'value="{DEMO_AUTHORITY}"' in dev and DEMO_LICENCE_NUMBER in dev
    for env in ("testing", "assessment"):
        html = make_app(env).test_client().get("/register").get_data(as_text=True)
        assert f'value="{DEMO_AUTHORITY}"' not in html
        assert DEMO_LICENCE_NUMBER not in html


def test_registration_form_with_demo_licence(make_app):
    dev = make_app("development")
    with dev.test_request_context():
        form = RegistrationForm(formdata=_form_data(licence_authority=DEMO_AUTHORITY, licence_number="AURA-DEMO-0001"), meta={"csrf": False})
        assert form.validate(), form.errors
    testing = make_app("testing")
    with testing.test_request_context():
        form = RegistrationForm(formdata=_form_data(licence_authority=DEMO_AUTHORITY, licence_number="AURA-DEMO-0001"), meta={"csrf": False})
        assert not form.validate()
        assert "licence_authority" in form.errors
