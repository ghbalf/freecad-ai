"""modify_property ViewObject support, no-op guard, and list_properties."""

import types

from freecad_ai.tools import freecad_tools as ft


class _Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)

    def getTypeIdOfProperty(self, name):
        return getattr(self, "_types", {}).get(name, "")


def _doc_with(obj):
    return types.SimpleNamespace(
        Objects=[obj],
        getObject=lambda n: obj if n == getattr(obj, "Name", None) else None)


def _run_modify(monkeypatch, obj, prop, value):
    monkeypatch.setattr(ft, "_with_undo", lambda label, do: do(_doc_with(obj)))
    return ft._handle_modify_property(object_name=obj.Name,
                                      property_name=prop, value=value)


class TestModifyPropertyViewObject:
    def test_bare_name_falls_back_to_view_object(self, monkeypatch):
        view = _Obj(Fontsize=200.0,
                    _types={"Fontsize": "App::PropertyLength"})
        obj = _Obj(Name="Dimension", Label="Dimension",
                   TypeId="TechDraw::DrawViewDimension", _types={},
                   ViewObject=view)
        r = _run_modify(monkeypatch, obj, "Fontsize", 5.0)
        assert r.success, r.error
        assert view.Fontsize == 5.0
        assert "ViewObject.Fontsize" in r.output
        assert r.data["skip_recompute"] is True

    def test_explicit_viewobject_prefix(self, monkeypatch):
        view = _Obj(Fontsize=200.0,
                    _types={"Fontsize": "App::PropertyLength"})
        obj = _Obj(Name="Dimension", Label="Dimension",
                   TypeId="TechDraw::DrawViewDimension", _types={},
                   ViewObject=view)
        r = _run_modify(monkeypatch, obj, "ViewObject.Fontsize", 5.0)
        assert r.success, r.error
        assert view.Fontsize == 5.0

    def test_missing_view_property_still_reports_no_property(self, monkeypatch):
        obj = _Obj(Name="Box", Label="Box", TypeId="Part::Feature",
                   _types={}, Length=10.0)
        r = _run_modify(monkeypatch, obj, "Nope", 1)
        assert not r.success
        assert "has no property 'Nope'" in r.error


class TestModifyPropertyNoOpGuard:
    def test_same_value_does_not_touch_the_object(self, monkeypatch):
        class _Tracked:
            def __init__(self):
                object.__setattr__(self, "Name", "Dimension")
                object.__setattr__(self, "Label", "Dimension")
                object.__setattr__(self, "TypeId",
                                   "TechDraw::DrawViewDimension")
                object.__setattr__(self, "Scale", 1.0)
                object.__setattr__(self, "sets", [])

            def __setattr__(self, key, value):
                if key != "sets":
                    self.sets.append((key, value))
                object.__setattr__(self, key, value)

            def getTypeIdOfProperty(self, name):
                return "App::PropertyFloat" if name == "Scale" else ""

        obj = _Tracked()
        r = _run_modify(monkeypatch, obj, "Scale", "*1")
        assert r.success, r.error
        assert "unchanged" in r.output
        assert r.data["changed"] is False
        assert obj.sets == [], "a no-op write must not touch the property"
        assert obj.Scale == 1.0

    def test_with_undo_skips_recompute_when_requested(self, monkeypatch):
        class _Doc:
            def __init__(self):
                self.Objects = []
                self.recomputes = 0
                self.commits = 0
                self.aborts = 0

            def openTransaction(self, name):
                pass

            def commitTransaction(self):
                self.commits += 1

            def abortTransaction(self):
                self.aborts += 1

            def recompute(self, *a, **k):
                self.recomputes += 1

        doc = _Doc()
        monkeypatch.setattr(
            "freecad_ai.core.active_document.get_synced_active_document",
            lambda: doc)
        res = ft._with_undo(
            "No-op", lambda d: ft.ToolResult(
                success=True, output="ok", data={"skip_recompute": True}))
        assert res.success
        assert doc.commits == 1
        assert doc.recomputes == 0


class TestListProperties:
    def _obj(self):
        view = _Obj(
            PropertiesList=["Fontsize", "Font"],
            _types={"Fontsize": "App::PropertyLength",
                    "Font": "App::PropertyFont"},
            Fontsize=200.0, Font="Noto Sans")
        return _Obj(
            Name="Dimension", Label="Dimension",
            TypeId="TechDraw::DrawViewDimension",
            PropertiesList=["Scale", "Width"],
            _types={"Scale": "App::PropertyFloat",
                    "Width": "App::PropertyLength"},
            Scale=1.0, Width=10.0, ViewObject=view)

    def test_lists_data_and_view_properties(self, monkeypatch):
        obj = self._obj()
        monkeypatch.setattr(
            "freecad_ai.core.active_document.resolve_active_document",
            lambda: _doc_with(obj))
        r = ft._handle_list_properties("Dimension")
        assert r.success, r.error
        assert "Data:" in r.output and "View:" in r.output
        assert "Scale (App::PropertyFloat) = 1.0" in r.output
        assert "Fontsize (App::PropertyLength) = 200.0" in r.output
        assert "Font (App::PropertyFont) = Noto Sans" in r.output

    def test_reports_missing_gui_view(self, monkeypatch):
        obj = self._obj()
        del obj.ViewObject
        monkeypatch.setattr(
            "freecad_ai.core.active_document.resolve_active_document",
            lambda: _doc_with(obj))
        r = ft._handle_list_properties("Dimension")
        assert r.success, r.error
        assert "View: (unavailable" in r.output

    def test_registered_in_default_registry(self):
        from freecad_ai.tools.setup import create_default_registry
        registry = create_default_registry(include_mcp=False)
        assert registry.get("list_properties") is ft.LIST_PROPERTIES
        assert ft.LIST_PROPERTIES.category == "query"
