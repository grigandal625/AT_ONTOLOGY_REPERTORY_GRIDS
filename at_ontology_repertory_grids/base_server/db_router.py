class DBRouter:
    ROUTE_APP_LABELS = {
        "ontology": "ontology",
        "ontology_model": "ontology",
        "course_structure": "structure",
    }

    def db_for_read(self, model, **hints):
        return self.ROUTE_APP_LABELS.get(model._meta.app_label)

    def db_for_write(self, model, **hints):
        return self.ROUTE_APP_LABELS.get(model._meta.app_label)

    def allow_relation(self, obj1, obj2, **hints):
        if (
            obj1._meta.app_label in self.ROUTE_APP_LABELS
            or obj2._meta.app_label in self.ROUTE_APP_LABELS
        ):
            return True
        return None

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if app_label in self.ROUTE_APP_LABELS:
            return db == self.ROUTE_APP_LABELS[app_label]
        return db == "default"
