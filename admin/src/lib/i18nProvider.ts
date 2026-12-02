import defaultMessages from "ra-language-english";
import polyglotI18nProvider from "ra-i18n-polyglot";

// Plain empty states for OSS-DLP's lists, on top of the default English messages.
const messages = {
  ...defaultMessages,
  resources: {
    findings: { empty: "Nothing found yet" },
    audit: { empty: "No detections yet" },
    vault: { empty: "The vault is empty" },
    access: {
      empty: "No access events yet. Failed logins, lockouts, unlocks and restores show up here.",
    },
  },
};

export const i18nProvider = polyglotI18nProvider(
  () => messages,
  "en",
  [{ name: "en", value: "English" }],
  { allowMissing: true },
);
