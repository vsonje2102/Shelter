"""Why an act is not done. The page shows the words "no_<code>" in the person's language (travel/words.py)."""


class Refused(Exception):
    def __init__(self, code, **values):
        super().__init__(code)
        self.code, self.values = code, values
