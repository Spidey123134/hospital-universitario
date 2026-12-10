"use strict";

for (const toggle of document.querySelectorAll("[data-password-toggle]")) {
    toggle.addEventListener("click", () => {
        const field = document.getElementById(toggle.dataset.passwordToggle);
        if (!field) return;
        const show = field.type === "password";
        field.type = show ? "text" : "password";
        toggle.setAttribute("aria-pressed", String(show));
        toggle.textContent = show ? "Ocultar" : "Mostrar";
    });
}

for (const wrapper of document.querySelectorAll("[data-lookup]")) {
    const input = wrapper.querySelector("[data-query]");
    const value = wrapper.querySelector("[data-value]");
    const results = wrapper.querySelector("[data-results]");
    if (!input || !value || !results) continue;

    let pending;
    let controller;
    let revision = 0;
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "button secondary lookup-toggle";
    toggle.textContent = "Ver opciones ▾";
    toggle.setAttribute("aria-expanded", "false");
    input.placeholder ||= "Escribe para filtrar las opciones";
    results.id ||= "opciones-" + [...document.querySelectorAll("[data-lookup]")].indexOf(wrapper);
    toggle.setAttribute("aria-controls", results.id);
    results.setAttribute("aria-label", "Opciones disponibles");
    input.setAttribute("aria-controls", results.id);
    input.insertAdjacentElement("afterend", toggle);

    function clear() {
        revision += 1;
        clearTimeout(pending);
        controller?.abort();
        results.replaceChildren();
        toggle.setAttribute("aria-expanded", "false");
    }

    function show(text) {
        const status = document.createElement("p");
        status.setAttribute("role", "status");
        status.textContent = text;
        results.replaceChildren(status);
    }

    function select(option) {
        input.value = option.label;
        value.value = option.id;
        if (wrapper.dataset.lookupEmail) {
            document.getElementById(wrapper.dataset.lookupEmail).value = option.email || "";
        }
        input.setCustomValidity("");
        value.dispatchEvent(new Event("change", { bubbles: true }));
        clear();
        input.focus();
    }

    async function search(term, currentRevision) {
        controller = new AbortController();
        const url = new URL(wrapper.dataset.lookup, location.origin);
        if (url.origin !== location.origin) return;
        url.searchParams.set("q", term);
        toggle.setAttribute("aria-expanded", "true");
        show("Buscando…");
        try {
            const response = await fetch(url, { signal: controller.signal, headers: { Accept: "application/json" } });
            if (!response.ok) throw new Error("Búsqueda no disponible");
            const { options } = await response.json();
            if (currentRevision !== revision) return;
            if (!Array.isArray(options) || options.length === 0) {
                show("No hay coincidencias.");
                return;
            }
            results.replaceChildren(...options.map((option) => {
                const button = document.createElement("button");
                button.type = "button";
                button.textContent = option.label;
                button.addEventListener("click", () => select(option));
                return button;
            }));
        } catch (error) {
            if (error.name !== "AbortError" && currentRevision === revision) {
                show("No se pudo buscar. Intenta otra vez.");
            }
        }
    }

    function schedule() {
        const term = input.value.trim();
        clear();
        pending = setTimeout(() => search(term, revision), 160);
    }

    input.addEventListener("input", () => {
        value.value = "";
        input.setCustomValidity(input.value.trim() ? "Elige una opción de la lista." : "");
        schedule();
    });
    toggle.addEventListener("click", () => {
        if (toggle.getAttribute("aria-expanded") === "true") clear();
        else {
            clear();
            search("", revision);
        }
    });
    wrapper.addEventListener("keydown", (event) => {
        const buttons = [...results.querySelectorAll("button")];
        if (event.key === "Escape") {
            clear();
            input.focus();
        } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            const position = buttons.indexOf(document.activeElement);
            const next = event.key === "ArrowDown" ? buttons[position + 1] : buttons[position - 1] || input;
            if (!next && document.activeElement === input) {
                event.preventDefault();
                clear();
                search(value.value ? "" : input.value.trim(), revision);
            }
            if (next) {
                event.preventDefault();
                next.focus();
            }
        }
    });
    wrapper.addEventListener("focusout", (event) => {
        if (event.relatedTarget && !wrapper.contains(event.relatedTarget)) clear();
    });
}

const unsaved = new Set();
for (const form of document.querySelectorAll("form[data-dirty], form[data-unsaved]")) {
    const initial = new URLSearchParams(new FormData(form)).toString();
    function compare() {
        const current = new URLSearchParams(new FormData(form)).toString();
        if (initial === current) unsaved.delete(form);
        else unsaved.add(form);
    }
    form.addEventListener("input", compare);
    form.addEventListener("change", compare);
    form.addEventListener("submit", () => unsaved.delete(form));
}

window.addEventListener("beforeunload", (event) => {
    if (unsaved.size) {
        event.preventDefault();
        event.returnValue = true;
    }
});

for (const form of document.querySelectorAll("form[data-confirm]")) {
    form.addEventListener("submit", (event) => {
        if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
}

const tourSteps = [
    { path: "/", title: "Hospital Universitario", text: "Recorre el sistema desde la búsqueda de un paciente hasta la atención y el cobro. Las pantallas dependen de tu cuenta." },
    { path: "/", aim: "[data-tour='home-search'], .home-tasks, #main-nav", title: "Inicio", text: "Elige un paciente de la lista y abre su expediente. También puedes abrir el directorio completo." },
    { path: "/pacientes", aim: "[data-tour='patient-search'] > summary, h1", title: "Filtrar pacientes", text: "Ya puedes ver la lista. Abre Filtrar pacientes para elegir un diagnóstico o combinar edad, citas y pagos según tu cuenta." },
    { path: "/pacientes", aim: "[data-tour='patient-record'], table tbody td a, h1", title: "Expediente", text: "Pulsa el nombre de una persona para abrir su expediente. Desde allí puedes consultar su información y continuar con una cita o un cobro." },
    { path: "/citas", aim: "[data-tour='activity-filters'], .page-heading, h1", title: "Citas", text: "Busca una cita por persona o fecha. Si alguien pide otro horario, abre la cita y usa Reprogramar cuando la acción esté disponible." },
    { path: "/atencion", aim: "[data-tour='activity-list'] article:first-child, h1", title: "Atención médica", text: "Cada consulta muestra sus acciones. Al emitir una receta, elige un medicamento del catálogo y escribe cómo se indicó." },
    { path: "/hospitalizacion", aim: "form[role='search'], .page-heading, h1", title: "Hospitalización", text: "Revisa quién está internado y qué camas están disponibles. La salida prevista sirve para organizarse, y confirmar el alta libera la cama." },
    { path: "/enfermeria", aim: "form[role='search'], .page-heading, h1", title: "Enfermería", text: "Encuentra la estancia de la persona. Registra las notas y revisa su cama desde el mismo lugar." },
    { path: "/farmacia", url: "/farmacia?ver=stock", aim: "[data-tour='pharmacy-list'] tbody tr:first-child, h1", title: "Existencias de farmacia", text: "La lista muestra los medicamentos. Cuando tu perfil tiene permiso, puedes ver su existencia o abrir una receta desde el medicamento." },
    { path: "/farmacia", url: "/farmacia?ver=pendientes", aim: "a[href*='/entregar'], [data-tour='pharmacy-sections'], h1", title: "Entregar medicamentos", text: "Abre la receta pendiente, elige el lote y registra la cantidad entregada. La existencia se actualiza con la entrega." },
    { path: "/laboratorio", aim: "form[role='search'], .page-heading, h1", title: "Estudios y laboratorio", text: "Las órdenes muestran qué estudios se pidieron. Abre una orden pendiente para registrar el resultado autorizado." },
    { path: "/cobros", aim: "form[role='search'], .page-heading, h1", title: "Cobros", text: "Busca la factura por folio o paciente. Al abrirla verás los conceptos y cuánto queda por pagar." },
    { path: "/cobros", aim: "[data-tour='receipts'], table tbody td a, h1", title: "Comprobantes de pago", text: "Abre una factura para ver los pagos registrados. Puedes abrir un comprobante e imprimirlo desde el navegador." },
    { path: "/administracion", aim: "[data-tour='admin-tools'], .page-heading, h1", title: "Administración", text: "Aquí quedan las cuentas, el personal y las tareas de mantenimiento. Por ejemplo, desde aquí se asignan los roles de una cuenta." },
    { path: "/ayuda", aim: "[aria-labelledby='faq-title'], h1", title: "Ayuda", text: "Si dudas sobre una tarea, abre Ayuda. Las preguntas frecuentes se pueden consultar en cualquier momento." },
    { path: "/", title: "Gracias", text: "Ya puedes presentar las áreas disponibles. Al finalizar volverás a la pantalla donde comenzaste." },
];

const tourStorage = "hospital-tour";
const tourRestore = "hospital-tour-restore";
const shell = document.getElementById("site-shell");
const primaryNavigation = document.getElementById("main-nav");
let tour = null;
let layer = null;
let focusBeforeTour = null;

function tourElement(tag, className, content = "") {
    const element = document.createElement(tag);
    element.className = className;
    element.textContent = content;
    return element;
}

function availableSteps() {
    const paths = new Set(["/", "/ayuda"]);
    for (const link of primaryNavigation?.querySelectorAll("a[href]") || []) paths.add(link.pathname);
    return tourSteps.filter((step) => paths.has(step.path));
}

function currentStep(step) {
    return step && (step.url ? location.pathname + location.search === step.url : location.pathname === step.path);
}

function targetFor(step) {
    for (const selector of step?.aim?.split(",") || []) {
        const candidate = document.querySelector(selector);
        if (candidate?.getClientRects().length) return candidate;
    }
    return null;
}

function saveTour() {
    try { sessionStorage.setItem(tourStorage, JSON.stringify(tour)); } catch (_) { /* La vista actual puede seguir sin almacenamiento. */ }
}

function loadTour() {
    try { return JSON.parse(sessionStorage.getItem(tourStorage) || "null"); } catch (_) { return null; }
}

function clearSavedTour() {
    try { sessionStorage.removeItem(tourStorage); } catch (_) { /* No hay almacenamiento que limpiar. */ }
}

function finishTour() {
    if (!tour) return;
    const origin = new URL(tour.origin || "/", location.origin);
    const scroll = tour.scroll;
    tour = null;
    clearSavedTour();
    layer?.remove();
    layer = null;
    shell.inert = false;
    if (origin.origin === location.origin && origin.href !== location.href) {
        try { sessionStorage.setItem(tourRestore, JSON.stringify({ path: origin.pathname + origin.search + origin.hash, scroll })); } catch (_) { /* Se conserva la pantalla sin desplazamiento. */ }
        location.replace(origin.href);
        return;
    }
    focusBeforeTour?.focus({ preventScroll: true });
    window.scrollTo(0, scroll || 0);
}

function startTour(event) {
    if (!primaryNavigation) return;
    event?.preventDefault();
    if (tour) return;
    if (unsaved.size) {
        if (!document.getElementById("tour-unsaved")) {
            const warning = tourElement("p", "notice", "Guarda tus cambios antes de iniciar el recorrido.");
            warning.id = "tour-unsaved";
            warning.setAttribute("role", "status");
            document.getElementById("contenido")?.prepend(warning);
        }
        return;
    }
    document.getElementById("tour-unsaved")?.remove();
    focusBeforeTour = document.activeElement;
    tour = { index: 0, origin: location.pathname + location.search + location.hash, scroll: window.scrollY };
    showTour();
}

function moveTour(amount) {
    if (!tour) return;
    const next = tour.index + amount;
    if (next < 0) return;
    if (next >= availableSteps().length) {
        finishTour();
        return;
    }
    tour.index = next;
    showTour();
}

function positionTour() {
    if (!layer || !tour) return;
    const panel = layer.querySelector(".tour-panel");
    const halo = layer.querySelector(".tour-halo");
    const arrow = layer.querySelector(".tour-arrow");
    const step = availableSteps()[tour.index];
    const target = targetFor(step);
    const rect = target?.getBoundingClientRect();
    const margin = 14;
    const gap = 16;
    const width = panel.offsetWidth;
    const height = panel.offsetHeight;
    const clip = (value, maximum) => Math.max(margin, Math.min(value, maximum - margin));
    const center = () => {
        panel.style.left = `${clip((innerWidth - width) / 2, innerWidth - width)}px`;
        panel.style.top = `${clip((innerHeight - height) / 2, innerHeight - height)}px`;
    };
    if (!rect || rect.width <= 0 || rect.bottom < 0 || rect.top >= innerHeight) {
        layer.classList.add("centered");
        center();
        return;
    }

    layer.classList.remove("centered");
    const left = Math.max(margin, rect.left - 6);
    const top = Math.max(margin, rect.top - 6);
    const right = Math.min(innerWidth - margin, rect.right + 6);
    const bottom = Math.min(innerHeight - margin, rect.bottom + 6);
    const haloWidth = Math.max(0, right - left);
    const haloHeight = Math.max(0, bottom - top);
    Object.assign(halo.style, { left: `${left}px`, top: `${top}px`, width: `${haloWidth}px`, height: `${haloHeight}px` });

    const middleX = left + haloWidth / 2;
    const middleY = top + haloHeight / 2;
    const centeredLeft = clip(middleX - width / 2, innerWidth - width);
    const centeredTop = clip(middleY - height / 2, innerHeight - height);
    const candidates = [
        { side: "bottom", x: centeredLeft, y: bottom + gap, space: innerHeight - bottom - height },
        { side: "top", x: centeredLeft, y: top - height - gap, space: top - height },
        { side: "right", x: right + gap, y: centeredTop, space: innerWidth - right - width },
        { side: "left", x: left - width - gap, y: centeredTop, space: left - width },
    ];
    let placement = candidates.find(({ space }) => space >= gap + margin);
    arrow.hidden = !placement;
    if (!placement) placement = candidates.reduce((best, item) => item.space > best.space ? item : best);
    const x = clip(placement.x, innerWidth - width);
    const y = clip(placement.y, innerHeight - height);
    panel.style.left = `${x}px`;
    panel.style.top = `${y}px`;
    arrow.style.left = `${placement.side === "left" ? x + width - 7 : placement.side === "right" ? x - 6 : Math.max(x + 18, Math.min(middleX - 6, x + width - 29))}px`;
    arrow.style.top = `${placement.side === "top" ? y + height - 7 : placement.side === "bottom" ? y - 6 : Math.max(y + 18, Math.min(middleY - 6, y + height - 29))}px`;
}

function showTour() {
    const steps = availableSteps();
    const step = steps[tour.index];
    if (!step) {
        finishTour();
        return;
    }
    saveTour();
    if (!currentStep(step)) {
        location.replace(step.url || step.path);
        return;
    }
    layer?.remove();
    targetFor(step)?.scrollIntoView({ block: "nearest" });
    layer = tourElement("div", "tour-layer");
    const halo = tourElement("div", "tour-halo");
    const arrow = tourElement("div", "tour-arrow");
    arrow.setAttribute("aria-hidden", "true");
    const panel = tourElement("section", "tour-panel");
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-modal", "true");
    panel.setAttribute("aria-labelledby", "tour-title");
    panel.setAttribute("aria-describedby", "tour-description");
    const counter = tourElement("span", "tour-caption", `Paso ${tour.index + 1} de ${steps.length}`);
    const title = tourElement("h2", "", step.title);
    title.id = "tour-title";
    const description = tourElement("p", "", step.text);
    description.id = "tour-description";
    const progress = tourElement("progress", "tour-progress");
    progress.max = steps.length;
    progress.value = tour.index + 1;
    progress.setAttribute("aria-label", "Avance del recorrido");
    const buttons = tourElement("div", "actions");
    const exit = tourElement("button", "secondary", "Salir");
    exit.type = "button";
    exit.addEventListener("click", finishTour);
    buttons.append(exit);
    if (tour.index > 0) {
        const back = tourElement("button", "secondary", "Anterior");
        back.type = "button";
        back.addEventListener("click", () => moveTour(-1));
        buttons.append(back);
    }
    const next = tourElement("button", "", tour.index + 1 === steps.length ? "Finalizar" : "Siguiente");
    next.type = "button";
    next.addEventListener("click", () => moveTour(1));
    buttons.append(next);
    panel.append(counter, progress, title, description, buttons);
    layer.append(halo, arrow, panel);
    shell.inert = true;
    document.body.append(layer);
    positionTour();
    next.focus({ preventScroll: true });
}

for (const link of document.querySelectorAll("[data-tour-start]")) link.addEventListener("click", startTour);
window.addEventListener("resize", positionTour);
window.addEventListener("scroll", positionTour, { passive: true });

document.addEventListener("keydown", (event) => {
    if (event.key === "F1" && primaryNavigation) startTour(event);
    if (!tour || !layer) return;
    if (event.key === "Escape") {
        event.preventDefault();
        finishTour();
    } else if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
        event.preventDefault();
        moveTour(event.key === "ArrowLeft" ? -1 : 1);
    } else if (event.key === "Tab") {
        const buttons = [...layer.querySelectorAll("button")];
        const index = buttons.indexOf(document.activeElement);
        const next = (index + (event.shiftKey ? buttons.length - 1 : 1)) % buttons.length;
        event.preventDefault();
        buttons[next].focus({ preventScroll: true });
    }
});

const savedTour = loadTour();
if (primaryNavigation && savedTour && Number.isInteger(savedTour.index) && currentStep(availableSteps()[savedTour.index])) {
    tour = savedTour;
    showTour();
} else {
    clearSavedTour();
    try {
        const restore = JSON.parse(sessionStorage.getItem(tourRestore) || "null");
        sessionStorage.removeItem(tourRestore);
        if (restore?.path === location.pathname + location.search + location.hash) window.scrollTo(0, restore.scroll || 0);
    } catch (_) { /* La página mantiene su posición habitual. */ }
}
