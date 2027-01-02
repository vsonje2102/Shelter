"""What the manager and accounts see and may do on the page of a trip. Used by trip_views.trip."""


def context(viewer, trip, found):
    """found: money.Totals of the trip. The names start with office_."""
    return {}
