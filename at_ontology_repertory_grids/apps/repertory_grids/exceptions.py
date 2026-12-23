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


class ModelSettingsRequiredConflict(APIException):
    status_code = 409
    default_code = "model_settings_required"
    default_detail = "Для модели онтологии не заданы настройки вершин и связей"

    def __init__(self, detail: str | None = None):
        super().__init__(code=self.default_code)
        self.detail = {
            "detail": detail or self.default_detail,
            "code": self.default_code,
        }


class ModelSettingsInvalidConflict(APIException):
    status_code = 409
    default_code = "model_settings_invalid"
    default_detail = "Сохранённые настройки модели онтологии некорректны"

    def __init__(self, detail: str | None = None):
        super().__init__(code=self.default_code)
        self.detail = {
            "detail": detail or self.default_detail,
            "code": self.default_code,
        }
