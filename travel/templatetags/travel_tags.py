from django import template

from travel import words

register = template.Library()


@register.filter
def rupees(amount):
    return words.rupees(amount)


@register.simple_tag(takes_context=True)
def say(context, _text, **values):
    """{% say "no_twin" n=3 name=person %}: a text with values, in the language of the page. {{ w.back }} is enough without."""
    return words.say(context["language"], _text, **values)


@register.simple_tag(takes_context=True)
def word(context, start, code):
    """{% word "state" trip.state %}: the word for a code."""
    return words.words(context["language"]).get("{}_{}".format(start, code), code)


@register.simple_tag(takes_context=True)
def day(context, value, kind="short"):
    return {"short": words.day_short, "full": words.day_words, "long": words.day_long}[kind](value, context["language"]) if value else ""


@register.simple_tag(takes_context=True)
def span(context, start, end):
    return words.span(start, end, context["language"])


@register.simple_tag(takes_context=True)
def named(context, row):
    return words.named(row, context["language"])


@register.simple_tag(takes_context=True)
def count(context, name, number):
    """{% count "days" 3 %}: "3 days", "1 day"."""
    one = {"days": "day_1", "people": "person_1"}[name]
    return words.say(context["language"], one if number == 1 else name + "_n", n=number)
