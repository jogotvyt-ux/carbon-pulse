/* ============================================================
 * CARBON PULSE v0.2 • @estais_bem_morto
 * Temas, cores e seleção visual (A13)
 *
 * - Tokens aplicados em <html> via CSS vars (ui/css/themes.css)
 * - A logo NUNCA é deformada: só recebe filtro de tinta (CSS filter)
 * - Tema, cor personalizada e favoritos ficam em localStorage
 * ============================================================ */
(function () {
  "use strict";

  const STORAGE = {
    theme: "carbonpulse.theme",
    custom: "carbonpulse.custom_color",
    favorites: "carbonpulse.color_favorites",
  };

  const DEFAULT_THEME = "blood-carbon";

  // BEGIN COLORS
  const COLORS = {
    carbon_black: "#050505",
    amoled_black: "#000000",
    obsidian: "#0a0a0c",
    graphite: "#141416",
    gunmetal: "#1c1d21",
    steel_grey: "#2a2c31",
    ash_grey: "#3a3d44",
    slate_grey: "#4b4f58",
    metallic_grey: "#6b7078",
    silver: "#9aa0a8",
    platinum: "#c9ced6",
    ghost_white: "#e8eaee",
    pure_white: "#ffffff",
    blood_red: "#b3121b",
    blood_dark: "#6e0c12",
    crimson: "#d7263d",
    neon_red: "#ff2d3f",
    scarlet: "#ff4433",
    rose_red: "#ff6b7a",
    ember: "#ff7a45",
    amber: "#ffb020",
    gold: "#d4af37",
    honey: "#ffcf4d",
    copper: "#c46a3a",
    tangerine: "#ff8c1a",
    matrix_green: "#22ff66",
    emerald: "#10b981",
    jade: "#2fd6a0",
    lime: "#a3ff3c",
    forest: "#14532d",
    mint: "#8fffd2",
    toxic_green: "#b6ff2e",
    cyan: "#22d3ee",
    ice_blue: "#9fe8ff",
    neon_blue: "#2f8dff",
    electric_blue: "#4d7cff",
    azure: "#1e90ff",
    cobalt: "#1e40af",
    navy: "#0b1e3a",
    midnight_blue: "#0a1226",
    deep_space: "#050b18",
    glacier: "#d8f3ff",
    arctic_blue: "#7fdbff",
    violet: "#8b5cf6",
    purple: "#a855f7",
    neon_purple: "#c026d3",
    galaxy_purple: "#6d28d9",
    lavender: "#c4b5fd",
    magenta: "#ff2da6",
    pink: "#ff5c8a",
    cyber_yellow: "#f5ff2e",
    titanium: "#8e949c",
    bronze: "#a97142",
    snow: "#f4f7fb",
    frost: "#e6f4fa",
    christmas_green: "#0f7a3d",
    christmas_red: "#d61f2c",
    candy_cane: "#ffdfe3",
    winter_blue: "#123c69",
    warning_orange: "#ff9f1c",
    danger_red: "#ff3b30",
    success_green: "#34d399",
    info_blue: "#38bdf8",
    muted_text: "#8a9099",
    shadow_black: "#010103",
  };
  // END COLORS

  // BEGIN THEMES
  const THEMES = {
    "blood-carbon": { label: "Blood Carbon", accent: COLORS.blood_red, accent2: COLORS.neon_red, bg: COLORS.carbon_black, text: COLORS.ghost_white, light: false },
    "pure-amoled": { label: "Pure AMOLED", accent: COLORS.ghost_white, accent2: COLORS.silver, bg: COLORS.amoled_black, text: COLORS.pure_white, light: false },
    "midnight": { label: "Midnight", accent: COLORS.azure, accent2: COLORS.cyan, bg: COLORS.midnight_blue, text: COLORS.frost, light: false },
    "cyber-red": { label: "Cyber Red", accent: COLORS.neon_red, accent2: COLORS.scarlet, bg: COLORS.obsidian, text: COLORS.ghost_white, light: false },
    "neon-blue": { label: "Neon Blue", accent: COLORS.neon_blue, accent2: COLORS.cyan, bg: COLORS.deep_space, text: COLORS.ghost_white, light: false },
    "purple-galaxy": { label: "Purple Galaxy", accent: COLORS.galaxy_purple, accent2: COLORS.magenta, bg: COLORS.deep_space, text: COLORS.ghost_white, light: false },
    "matrix": { label: "Matrix", accent: COLORS.matrix_green, accent2: COLORS.toxic_green, bg: COLORS.amoled_black, text: COLORS.mint, light: false },
    "emerald": { label: "Emerald", accent: COLORS.emerald, accent2: COLORS.jade, bg: COLORS.obsidian, text: COLORS.mint, light: false },
    "arctic": { label: "Arctic", accent: COLORS.arctic_blue, accent2: COLORS.azure, bg: COLORS.snow, text: COLORS.carbon_black, light: true },
    "titanium": { label: "Titanium", accent: COLORS.titanium, accent2: COLORS.silver, bg: COLORS.gunmetal, text: COLORS.ghost_white, light: false },
    "cyberpunk": { label: "Cyberpunk", accent: COLORS.cyber_yellow, accent2: COLORS.magenta, bg: COLORS.obsidian, text: COLORS.ghost_white, light: false },
    "gold": { label: "Gold", accent: COLORS.gold, accent2: COLORS.honey, bg: COLORS.obsidian, text: COLORS.ghost_white, light: false },
    "christmas": { label: "Christmas", accent: COLORS.christmas_red, accent2: COLORS.christmas_green, bg: COLORS.carbon_black, text: COLORS.candy_cane, light: false },
  };
  // END THEMES

  /* ---------------- Matemática de cor ---------------- */

  function clamp(value, min, max) {
    const number = Number(value);
    if (!Number.isFinite(number)) return min;
    return Math.min(max, Math.max(min, number));
  }

  function rgbToHex(r, g, b) {
    const channel = (value) =>
      clamp(Math.round(value), 0, 255).toString(16).padStart(2, "0");
    return "#" + channel(r) + channel(g) + channel(b);
  }

  function normalizeHex(value) {
    if (typeof value !== "string") return null;
    let raw = value.trim().toLowerCase();
    if (!raw) return null;
    if (raw.startsWith("rgb")) {
      const match = raw.match(/(\d{1,3})\D+(\d{1,3})\D+(\d{1,3})/);
      if (!match) return null;
      const parts = match.slice(1).map(Number);
      if (parts.some((part) => part < 0 || part > 255)) return null;
      return rgbToHex(parts[0], parts[1], parts[2]);
    }
    if (!raw.startsWith("#")) {
      if (/^[0-9a-f]{3}$/.test(raw) || /^[0-9a-f]{6}$/.test(raw)) raw = "#" + raw;
      else return null;
    }
    const hex = raw.slice(1);
    if (/^[0-9a-f]{3}$/.test(hex)) {
      return "#" + hex.split("").map((char) => char + char).join("");
    }
    if (/^[0-9a-f]{6}$/.test(hex)) return "#" + hex;
    return null;
  }

  function hexToRgb(value) {
    const hex = normalizeHex(value);
    if (!hex) return null;
    return {
      r: parseInt(hex.slice(1, 3), 16),
      g: parseInt(hex.slice(3, 5), 16),
      b: parseInt(hex.slice(5, 7), 16),
    };
  }

  function hexToHsl(value) {
    const rgb = hexToRgb(value);
    if (!rgb) return null;
    const r = rgb.r / 255;
    const g = rgb.g / 255;
    const b = rgb.b / 255;
    const max = Math.max(r, g, b);
    const min = Math.min(r, g, b);
    const l = (max + min) / 2;
    let h = 0;
    let s = 0;
    if (max !== min) {
      const delta = max - min;
      s = l > 0.5 ? delta / (2 - max - min) : delta / (max + min);
      if (max === r) h = (g - b) / delta + (g < b ? 6 : 0);
      else if (max === g) h = (b - r) / delta + 2;
      else h = (r - g) / delta + 4;
      h *= 60;
    }
    return { h, s: s * 100, l: l * 100 };
  }

  function hslToHex(h, s, l) {
    const hue = ((h % 360) + 360) % 360;
    const sat = clamp(s, 0, 100) / 100;
    const light = clamp(l, 0, 100) / 100;
    const c = (1 - Math.abs(2 * light - 1)) * sat;
    const x = c * (1 - Math.abs(((hue / 60) % 2) - 1));
    const m = light - c / 2;
    let rgb;
    if (hue < 60) rgb = [c, x, 0];
    else if (hue < 120) rgb = [x, c, 0];
    else if (hue < 180) rgb = [0, c, x];
    else if (hue < 240) rgb = [0, x, c];
    else if (hue < 300) rgb = [x, 0, c];
    else rgb = [c, 0, x];
    return rgbToHex.apply(null, rgb.map((part) => Math.round((part + m) * 255)));
  }

  function relativeLuminance(value) {
    const rgb = hexToRgb(value);
    if (!rgb) return 0;
    const channels = [rgb.r, rgb.g, rgb.b].map((channel) => {
      const c = channel / 255;
      return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
  }

  function contrastText(value) {
    return relativeLuminance(value) > 0.18 ? "#050505" : "#ffffff";
  }

  function parseColor(value) {
    const hex = normalizeHex(value);
    if (!hex) return null;
    return { hex, rgb: hexToRgb(hex), hsl: hexToHsl(hex) };
  }

  /**
   * Filtro CSS monocromático/tinta para a logo, sem redimensionar nada.
   * Parte de uma silhueta e gira o matiz até a cor pedida.
   */
  function logoFilterFor(value) {
    const hex = normalizeHex(value);
    if (!hex) return "none";
    const hsl = hexToHsl(hex);
    if (hsl.s < 6) {
      const brightness = clamp(0.35 + hsl.l / 100, 0.3, 1.8).toFixed(2);
      return `grayscale(1) brightness(${brightness}) contrast(1.05)`;
    }
    const hue = Math.round((hsl.h + 320) % 360);
    const saturation = clamp(hsl.s / 9, 1.4, 9).toFixed(2);
    const brightness = clamp(0.55 + hsl.l / 110, 0.55, 1.5).toFixed(2);
    return (
      "brightness(0) saturate(100%) invert(1) sepia(1) " +
      `saturate(${saturation}) hue-rotate(${hue}deg) brightness(${brightness})`
    );
  }

  /* ---------------- Persistência ---------------- */

  function readStore(key, fallback) {
    try {
      const value = window.localStorage.getItem(key);
      return value === null ? fallback : value;
    } catch (error) {
      return fallback;
    }
  }

  function writeStore(key, value) {
    try {
      window.localStorage.setItem(key, value);
    } catch (error) {
      /* armazenamento indisponível: segue sem persistir */
    }
  }

  function removeStore(key) {
    try {
      window.localStorage.removeItem(key);
    } catch (error) {
      /* armazenamento indisponível */
    }
  }

  /* ---------------- Aplicação de tema/cor ---------------- */

  const CUSTOM_PROPS = [
    "--cp-accent",
    "--cp-accent-2",
    "--cp-accent-contrast",
    "--cp-accent-soft",
    "--cp-glow",
    "--cp-logo-filter",
  ];

  function clearCustomAccent() {
    const root = document.documentElement;
    CUSTOM_PROPS.forEach((prop) => root.style.removeProperty(prop));
    delete root.dataset.customColor;
  }

  function emitChange(theme, custom) {
    document.dispatchEvent(
      new CustomEvent("cp:themechange", {
        detail: { theme, custom, light: isLightTheme() },
      })
    );
  }

  /** Aplica um tema nomeado (remove a cor personalizada, salvo keepCustom). */
  function applyTheme(id, options) {
    const settings = options || {};
    const themeId = THEMES[id] ? id : DEFAULT_THEME;
    const theme = THEMES[themeId];
    clearCustomAccent();
    if (!settings.keepCustom) removeStore(STORAGE.custom);
    const root = document.documentElement;
    root.dataset.theme = themeId;
    root.dataset.themeMode = theme.light ? "light" : "dark";
    if (settings.persist !== false) writeStore(STORAGE.theme, themeId);
    emitChange(themeId, null);
    return themeId;
  }

  /** Aplica uma cor de destaque personalizada (HEX, RGB ou nome CSS). */
  function applyCustomColor(value, options) {
    const settings = options || {};
    const hex = normalizeHex(value);
    if (!hex) return false;
    const root = document.documentElement;
    const rgb = hexToRgb(hex);
    const hsl = hexToHsl(hex);
    const accent2 = hslToHex(
      hsl.h + 180,
      Math.max(35, hsl.s),
      clamp(hsl.l + 6, 25, 85)
    );
    root.style.setProperty("--cp-accent", hex);
    root.style.setProperty("--cp-accent-2", accent2);
    root.style.setProperty("--cp-accent-contrast", contrastText(hex));
    root.style.setProperty(
      "--cp-accent-soft",
      `rgba(${rgb.r}, ${rgb.g}, ${rgb.b}, 0.16)`
    );
    root.style.setProperty(
      "--cp-glow",
      `rgba(${rgb.r}, ${rgb.g}, ${rgb.b}, 0.45)`
    );
    root.style.setProperty("--cp-logo-filter", logoFilterFor(hex));
    root.dataset.customColor = hex;
    if (settings.persist !== false) writeStore(STORAGE.custom, hex);
    emitChange(root.dataset.theme || DEFAULT_THEME, hex);
    return true;
  }

  function getCurrentTheme() {
    return document.documentElement.dataset.theme || DEFAULT_THEME;
  }

  function isLightTheme() {
    return document.documentElement.dataset.themeMode === "light";
  }

  /* ---------------- Favoritos ---------------- */

  function getFavorites() {
    try {
      const parsed = JSON.parse(readStore(STORAGE.favorites, "[]"));
      if (!Array.isArray(parsed)) return [];
      return parsed
        .map(normalizeHex)
        .filter(Boolean)
        .filter((hex, index, list) => list.indexOf(hex) === index);
    } catch (error) {
      return [];
    }
  }

  function saveFavorite(value) {
    const hex = normalizeHex(value);
    if (!hex) return false;
    const favorites = getFavorites();
    if (!favorites.includes(hex)) {
      favorites.unshift(hex);
      writeStore(STORAGE.favorites, JSON.stringify(favorites.slice(0, 24)));
    }
    return true;
  }

  function removeFavorite(value) {
    const hex = normalizeHex(value);
    if (!hex) return;
    const favorites = getFavorites().filter((item) => item !== hex);
    writeStore(STORAGE.favorites, JSON.stringify(favorites));
  }

  /* ---------------- Interface ---------------- */

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    Object.keys(attrs || {}).forEach((key) => {
      const value = attrs[key];
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = value;
      else if (key === "dataset") Object.assign(node.dataset, value);
      else if (key in node) node[key] = value;
      else node.setAttribute(key, value);
    });
    [].concat(children || []).forEach((child) => {
      if (child === null || child === undefined) return;
      node.appendChild(
        typeof child === "string" ? document.createTextNode(child) : child
      );
    });
    return node;
  }

  /** Monta a grade de seleção dos 13 temas dentro de ``container``. */
  function createThemePicker(container) {
    if (!container) return null;
    const grid = el("div", { class: "cp-theme-grid", role: "group" });
    Object.keys(THEMES).forEach((id) => {
      const theme = THEMES[id];
      const button = el("button", {
        type: "button",
        class: "cp-theme-option",
        title: theme.label,
        "aria-pressed": String(id === getCurrentTheme()),
        dataset: { themeId: id },
      });
      button.style.setProperty("--cp-theme-preview-bg", theme.bg);
      button.style.setProperty("--cp-theme-preview-accent", theme.accent);
      button.style.setProperty("--cp-theme-preview-accent2", theme.accent2);
      button.appendChild(
        el("span", { class: "cp-theme-option__swatch", "aria-hidden": "true" })
      );
      button.appendChild(
        el("span", { class: "cp-theme-option__label", text: theme.label })
      );
      button.addEventListener("click", () => applyTheme(id));
      grid.appendChild(button);
    });
    document.addEventListener("cp:themechange", (event) => {
      const active = event.detail.theme;
      grid.querySelectorAll(".cp-theme-option").forEach((option) => {
        option.setAttribute(
          "aria-pressed",
          String(option.dataset.themeId === active)
        );
      });
    });
    container.replaceChildren(grid);
    return grid;
  }

  /**
   * Monta o seletor de cor personalizada (HEX + RGB + prévia + favoritos).
   * ``options.labels`` permite trocar os textos (ex.: via i18n).
   */
  function createColorPicker(container, options) {
    if (!container) return null;
    const settings = options || {};
    const labels = Object.assign(
      {
        hex: "HEX",
        rgb: "RGB",
        apply: "Aplicar",
        favorite: "Favoritar",
        favorites: "Favoritos",
        empty: "Nenhuma cor favorita ainda.",
        invalid: "Cor inválida.",
        preview: "Prévia da cor",
      },
      settings.labels || {}
    );

    const root = document.documentElement;
    const currentTheme = THEMES[getCurrentTheme()] || THEMES[DEFAULT_THEME];
    const initial =
      normalizeHex(
        root.dataset.customColor ||
          root.style.getPropertyValue("--cp-accent") ||
          currentTheme.accent
      ) || THEMES[DEFAULT_THEME].accent;

    const preview = el("div", {
      class: "cp-preview",
      "aria-label": labels.preview,
      text: "Aa",
    });
    const nativeInput = el("input", {
      type: "color",
      class: "cp-input cp-input--color",
      "aria-label": labels.hex,
    });
    const hexInput = el("input", {
      type: "text",
      class: "cp-input",
      spellcheck: false,
      maxlength: 7,
      "aria-label": labels.hex,
    });
    const channels = ["r", "g", "b"].map((channel) =>
      el("input", {
        type: "number",
        class: "cp-input",
        min: 0,
        max: 255,
        "aria-label": channel.toUpperCase(),
      })
    );
    const [rInput, gInput, bInput] = channels;
    const applyButton = el("button", {
      type: "button",
      class: "cp-btn cp-btn--primary",
      text: labels.apply,
    });
    const favoriteButton = el("button", {
      type: "button",
      class: "cp-btn",
      text: "★ " + labels.favorite,
    });
    const message = el("span", { class: "cp-message", "aria-live": "polite" });
    const favoritesList = el("div", { class: "cp-favorites" });

    function updatePreview(hex) {
      preview.style.setProperty("--cp-preview-color", hex);
      preview.style.setProperty("--cp-preview-contrast", contrastText(hex));
    }

    function readRgbDraft() {
      return rgbToHex(Number(rInput.value), Number(gInput.value), Number(bInput.value));
    }

    function setDraft(value, source) {
      const hex = normalizeHex(value);
      if (!hex) return false;
      const rgb = hexToRgb(hex);
      nativeInput.value = hex;
      if (source !== "hex") hexInput.value = hex;
      if (source !== "rgb") {
        rInput.value = rgb.r;
        gInput.value = rgb.g;
        bInput.value = rgb.b;
      }
      updatePreview(hex);
      return true;
    }

    function renderFavorites() {
      favoritesList.replaceChildren();
      const favorites = getFavorites();
      if (!favorites.length) {
        favoritesList.appendChild(
          el("span", { class: "cp-favorites__empty", text: labels.empty })
        );
        return;
      }
      favorites.forEach((hex) => {
        const swatch = el("button", {
          type: "button",
          class: "cp-fav__swatch",
          title: hex,
          "aria-label": hex,
        });
        swatch.style.setProperty("--cp-fav-color", hex);
        swatch.addEventListener("click", () => {
          setDraft(hex);
          applyCustomColor(hex);
        });
        const remove = el("button", {
          type: "button",
          class: "cp-fav__remove",
          title: "× " + hex,
          text: "×",
        });
        remove.addEventListener("click", () => {
          removeFavorite(hex);
          renderFavorites();
        });
        favoritesList.appendChild(el("span", { class: "cp-fav" }, [swatch, remove]));
      });
    }

    nativeInput.addEventListener("input", () => setDraft(nativeInput.value, "native"));
    hexInput.addEventListener("input", () => setDraft(hexInput.value, "hex"));
    channels.forEach((input) =>
      input.addEventListener("input", () => setDraft(readRgbDraft(), "rgb"))
    );

    applyButton.addEventListener("click", () => {
      const hex = normalizeHex(hexInput.value) || readRgbDraft();
      if (applyCustomColor(hex)) {
        setDraft(hex);
        message.textContent = hex.toUpperCase();
      } else {
        message.textContent = labels.invalid;
      }
    });

    favoriteButton.addEventListener("click", () => {
      const hex = normalizeHex(hexInput.value) || readRgbDraft();
      if (saveFavorite(hex)) {
        renderFavorites();
        message.textContent = hex.toUpperCase();
      }
    });

    const picker = el("div", { class: "cp-color-picker" }, [
      preview,
      el("div", { class: "cp-picker-row" }, [nativeInput, hexInput]),
      el("div", { class: "cp-rgb" }, [
        el("label", { class: "cp-field" }, [el("span", { text: "R" }), rInput]),
        el("label", { class: "cp-field" }, [el("span", { text: "G" }), gInput]),
        el("label", { class: "cp-field" }, [el("span", { text: "B" }), bInput]),
      ]),
      el("div", { class: "cp-picker-actions" }, [applyButton, favoriteButton]),
      message,
      el("span", { class: "cp-field__label", text: labels.favorites }),
      favoritesList,
    ]);

    container.replaceChildren(picker);
    setDraft(initial);
    renderFavorites();
    return { element: picker, setDraft, renderFavorites };
  }

  /** Preenche qualquer container marcado com data-cp-theme-picker/color-picker. */
  function init() {
    document.querySelectorAll("[data-cp-theme-picker]").forEach((node) => {
      if (node.dataset.cpReady === "1") return;
      createThemePicker(node);
      node.dataset.cpReady = "1";
    });
    document.querySelectorAll("[data-cp-color-picker]").forEach((node) => {
      if (node.dataset.cpReady === "1") return;
      createColorPicker(node);
      node.dataset.cpReady = "1";
    });
  }

  function boot() {
    const storedTheme = readStore(STORAGE.theme, null);
    if (storedTheme && THEMES[storedTheme]) {
      applyTheme(storedTheme, { persist: false, keepCustom: true });
    }
    const storedCustom = readStore(STORAGE.custom, null);
    if (storedCustom) applyCustomColor(storedCustom, { persist: false });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => {
      boot();
      init();
    });
  } else {
    boot();
    init();
  }

  window.CarbonThemes = {
    COLORS,
    THEMES,
    THEME_IDS: Object.keys(THEMES),
    DEFAULT_THEME,
    STORAGE,
    normalizeHex,
    parseColor,
    hexToRgb,
    rgbToHex,
    hexToHsl,
    hslToHex,
    contrastText,
    logoFilterFor,
    applyTheme,
    applyCustomColor,
    getCurrentTheme,
    isLightTheme,
    getFavorites,
    saveFavorite,
    removeFavorite,
    createThemePicker,
    createColorPicker,
    init,
  };
})();
