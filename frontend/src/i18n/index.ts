import i18n from "i18next";
import { initReactI18next } from "react-i18next";

import arCommon from "@/locales/ar/common.json";
import enCommon from "@/locales/en/common.json";

export type SupportedLanguage = "ar" | "en";

export const DEFAULT_LANGUAGE: SupportedLanguage = "ar";

export function applyDocumentDirection(language: SupportedLanguage): void {
  const dir = language === "ar" ? "rtl" : "ltr";
  document.documentElement.lang = language;
  document.documentElement.dir = dir;
}

if (!i18n.isInitialized) {
  void i18n.use(initReactI18next).init({
    resources: {
      ar: { common: arCommon },
      en: { common: enCommon },
    },
    lng: DEFAULT_LANGUAGE,
    fallbackLng: "ar",
    defaultNS: "common",
    interpolation: {
      escapeValue: false,
    },
  });
}

applyDocumentDirection(DEFAULT_LANGUAGE);

i18n.on("languageChanged", (lng) => {
  const normalized: SupportedLanguage = lng === "en" ? "en" : "ar";
  applyDocumentDirection(normalized);
});

export default i18n;
