export default [
  {
    files: ["addon/**/*.js"],
    languageOptions: {
      ecmaVersion: 2021,
      sourceType: "script",
      globals: {
        CardService: "readonly",
        DocumentApp: "readonly",
        Drive: "readonly",
        PropertiesService: "readonly",
        ScriptApp: "readonly",
        UrlFetchApp: "readonly",
        Utilities: "readonly"
      }
    },
    rules: {
      "no-unused-vars": "off",
      "no-undef": "error"
    }
  }
];
