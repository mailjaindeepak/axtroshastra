"""Pure unit tests for the dashboard search/status helpers (no DB use)."""
import pytest

from dashboard.store import like_escape, parse_query, validate_delivery_status


@pytest.mark.parametrize("q", [
    "+91 90001 11499", "090001 11499", "9000111499", "91 9000111499",
    "9000-111-499", "(+91) 9000111499",
])
def test_phone_formats_all_become_exact_10(q):
    assert parse_query(q) == ("phone_exact", "9000111499")


@pytest.mark.parametrize("q", [
    "9000111499", "+919000111499", "+91 90001 11499", "90001 11499", "09000111499",
    "0919000111499", "091 9000111499", "00919000111499", "90001-11499", "919000111499",
    "0091 90001 11499",
])
def test_every_way_of_writing_one_number_gives_the_same_search(q):
    assert parse_query(q) == ("phone_exact", "9000111499")


@pytest.mark.parametrize("q,want", [
    ("0149", ("phone_sub", "0149")), ("0111", ("phone_sub", "0111")),
    ("01499", ("phone_sub", "01499")), ("00111", ("phone_sub", "00111")),
    ("0000", ("phone_sub", "0000")), ("001", ("too_short", "001")),
    ("0 149", ("phone_sub", "0149")),
    ("0090001114", ("phone_exact", "0090001114")),       # 10 digits with leading 00: searched as given
    ("009000111499", ("phone_full", "009000111499")),    # 00 + 10 digits is not a known prefix
    ("0449000111499", ("phone_full", "0449000111499")),
])
def test_leading_zero_fragments_are_searched_as_given(q, want):
    assert parse_query(q) == want


def test_phone_partial_and_short():
    assert parse_query("9000") == ("phone_sub", "9000")
    assert parse_query("900") == ("too_short", "900")


def test_phone_full_long():
    assert parse_query("12345678901234") == ("phone_full", "12345678901234")


def test_name_with_digits_is_name():
    assert parse_query("Rohan 9000") == ("name", "Rohan 9000")


def test_name_and_short():
    assert parse_query("  Rohan ") == ("name", "Rohan")
    assert parse_query("ab") == ("too_short", "ab")


def test_empty():
    assert parse_query("") == ("empty", "")
    assert parse_query("   ") == ("empty", "")
    assert parse_query(None) == ("empty", "")


def test_email_lowercased():
    assert parse_query("Rohan@Example.COM") == ("email", "rohan@example.com")


def test_payment_id():
    assert parse_query("pay_Abc123XyZ") == ("payment_id", "pay_Abc123XyZ")


def test_report_id_letters_only_token():
    # ~3.7% of real legacy ids (secrets.token_urlsafe(12)) contain no digit, "_" or "-"
    assert parse_query("AbCdEfGhIjKlMnOp") == ("report_id", "AbCdEfGhIjKlMnOp")


def test_report_id():
    assert parse_query("rep_AbCdEf123456") == ("report_id", "rep_AbCdEf123456")
    assert parse_query("k3J9-x_Qw8ZaB1cD") == ("report_id", "k3J9-x_Qw8ZaB1cD")


def test_like_escape():
    assert like_escape("50%_off\\x") == "50\\%\\_off\\\\x"
    assert like_escape("plain") == "plain"


def test_percent_underscore_input_is_name_not_wildcard():
    kind, value = parse_query("%%%")
    assert kind == "name" and like_escape(value) == "\\%\\%\\%"


@pytest.mark.parametrize("s", ["delivered", "failed", "pending", "sent", "read"])
def test_status_good(s):
    assert validate_delivery_status(f" {s} ", "  hi ") == (s, "hi")


@pytest.mark.parametrize("s", ["", None, "banana", "x" * 500])
def test_status_bad(s):
    with pytest.raises(ValueError):
        validate_delivery_status(s, "")


def test_note_limits():
    assert validate_delivery_status("sent", None) == ("sent", "")
    assert validate_delivery_status("sent", "a" * 200)[1] == "a" * 200
    with pytest.raises(ValueError):
        validate_delivery_status("sent", "a" * 201)


@pytest.mark.parametrize("bad", [5, 1e999, True, ["delivered"], {"a": 1}])
def test_status_and_note_must_be_text(bad):
    with pytest.raises(ValueError):
        validate_delivery_status(bad, "")
    with pytest.raises(ValueError):
        validate_delivery_status("sent", bad)
