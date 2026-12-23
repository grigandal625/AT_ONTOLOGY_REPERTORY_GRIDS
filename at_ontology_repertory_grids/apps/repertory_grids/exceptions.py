from rest_framework.exceptions import APIException


class MissingScoresConflict(APIException):
    status_code = 409
    default_code = "missing_scores"
    default_detail = "Не заполнены оценки решетки"

    def __init__(self, missing: list[dict]):
        self.missing = missing
        self.missing_count = len(missing)
        super().__init__(code="missing_scores")
        self.detail = {
            "detail": "Не заполнены оценки решетки; требуется подтверждение заполнения",
            "code": "missing_scores",
            "missing": missing,
            "missing_count": len(missing),
        }
