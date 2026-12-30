#include "Session.hpp"

namespace kpt {
using namespace ksapi;

bool Session::panel() {
    const auto failed = [](const char* reason) { log("panel failed: ",reason); return false; };
    auto libs = app.GetLibraryManager();
    if (!libs || !libs->GetProceduresLibraries()) return failed("catalog");
    // In v24 the runtime UniqueId can differ from the package name.
    library = libs->GetProceduresLibraries()->GetItemByName(L"KptProjection");
    if (!library || library->GetLibraryName()!=L"KptProjection") library = libs->GetCurrentLibrary();
    if (!library || library->GetLibraryName()!=L"KptProjection") return failed("library name");
    // KOMPAS resolves package-local fonts as file:///.../#family, independently
    // of the fonts registered in Windows. Keep its actual library URI.
    auto font = library->GetIconsFont();
    auto separator = font.rfind(L'#');
    if (separator == std::wstring::npos) return failed("font URI");
    font.replace(separator + 1, std::wstring::npos, monoFont);

    manager = app.CreatePropertyManager(false);
    if (!manager) return failed("manager");
    manager->SetCaption(L"Параметры");
    manager->SetSpecToolbar(pnEscHelp);
    manager->SetIcon(0xE101, font);
    auto tabs = manager->GetPropertyTabs();
    if (!tabs) return failed("tabs");
    modeTab = tabs->Add(L"Эскиз");
    if (!modeTab || !modeTab->GetPropertyControls()) return failed("controls");
    buttons = modeTab->GetPropertyControls()->Add(ksControlMultiButton);
    if (!buttons) return failed("radio buttons");
    buttons->SetId(100);
    buttons->SetName(L"");
    buttons->SetButtonsType(ksRadioButton);
    // The property control is the radio group. The spec toolbar presents the
    // same command IDs in the header. Never show a second row below it.
    for (const auto& m : modes) {
        int id = static_cast<int>(m.mode);
        buttons->AddButton(id,m.glyph);
        buttons->SetButtonIconFont(id,font);
        buttons->SetButtonTips(id,m.title);
        if (!manager->AddSpecToolbarButton(id,m.glyph,m.title,font)) return failed("toolbar");
    }
    buttons->SetVisible(false);
    syncPanel();
    panelEvents = manager->Events();
    if (!panelEvents) return failed("manager events");
    auto weak = weak_from_this();
    panelEvents->AddButtonClickHandler(owner,[weak](int id) {
        safely([&] { if(auto self=weak.lock()) self->button(id); });
        return true;
    });
    panelEvents->AddControlCommandHandler(owner,[weak](const IPropertyControlPtr& c,int id) {
        safely([&] { if(auto self=weak.lock(); self && c && c->GetId()==100) self->button(id); });
    });
    panelEvents->AddChangeControlValueHandler(owner,[weak](const IPropertyControlPtr& c) {
        safely([&] {
            if (auto self=weak.lock(); self && self->active() && c && c->GetId()==100)
                self->button(self->buttons->GetRadioButtonValue());
        });
    });
    panelEvents->AddButtonUpdateHandler(owner,[weak](int id,bool& enabled,int& checked) {
        safely([&] {
            if (auto self=weak.lock(); self && self->active() && modeFromButton(id)) {
                checked = id == static_cast<int>(self->state.mode());
                enabled = !self->state.pending() && !self->writing;
                self->settle();
            }
        });
        return true;
    });
    if (!manager->ShowTabs()) return failed("show");
    manager->SetVisible(true);
    if (!manager->UpdateTabs()) return failed("update");
    log("panel tabs=",tabs->GetCount()," mode=",buttons->GetRadioButtonValue());
    return true;
}

void Session::closePanel() noexcept {
    safely([&]{ if (panelEvents) panelEvents->RemoveAllHandlers(owner); });
    panelEvents=nullptr;
    safely([&]{ if (manager) manager->HideTabs(); });
    buttons=nullptr;
    // HideTabs leaves the tab in the manager. Identify ours by interface,
    // never by its localized caption, and leave other tabs untouched.
    safely([&] {
        if (!manager || !modeTab) return;
        auto tabs=manager->GetPropertyTabs();
        if (!tabs) return;
        for (int i=0;i<tabs->GetCount();++i) {
            if (tabs->GetItem(i)!=modeTab) continue;
            manager->ClearSpecToolbar();
            if (!tabs->Delete(i)) log("could not delete mode tab");
            break;
        }
        log("panel remaining=",tabs->GetCount());
    });
    modeTab=nullptr;
    manager=nullptr;
    library=nullptr;
}

void Session::button(int id) {
    if (!active() || updating || writing) return;
    if (id==pbEsc) {
        finish("panel close",true);
    } else if (id==pbHelp) {
        showHelp();
    } else if (auto m=modeFromButton(id); m && !state.pending()) {
        if (*m!=state.mode()) activate(*m);
        else syncPanel();
    }
}

void Session::showHelp() {
    if (!active() || !manager || !manager->IsActive()) return;
    const auto mode = state.mode();
    if (library && library->OpenHelp(static_cast<int>(mode))) return;
    const auto& def=definition(mode);
    std::wstring body=def.prompt;
    if (mode==Mode::centers) {
        body += L". Связь с отверстием сохраняет вспомогательная окружность. "
                L"Дуги и наклонные окружности, которые проецируются в эллипсы, пропускаются";
    }
    body += L".\n\nДля завершения команды нажмите Esc.";
    app.ShowMessageBox(body,def.title,ksMessageInformation,ksButtonSetOk,false);
}

void Session::syncPanel() {
    if (!active() || updating || !manager || !buttons) return;
    updating = true;
    safely([&] {
        const auto& def=definition(state.mode());
        manager->SetLabel(std::wstring(L"Эскиз > ") + def.title);
        manager->SetStatusMessage(detachedCenters && def.mode==Mode::centers
            ? restoreWarning
            : def.prompt);
        buttons->SetRadioButtonValue(static_cast<int>(def.mode));
        promptUntil={};
    });
    updating = false;
}

void Session::status(const wchar_t* text, int milliseconds) {
    if (active() && manager) {
        manager->SetStatusMessage(text);
        promptUntil = std::chrono::steady_clock::now() + std::chrono::milliseconds(milliseconds);
    }
}
} // namespace kpt
