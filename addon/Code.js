const APP_NAME = "Docs Redliner";
const DOCX_MIME_TYPE =
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
const GOOGLE_DOC_MIME_TYPE = "application/vnd.google-apps.document";
const BACKEND_BASE_URL_PROPERTY = "REDLINE_BACKEND_BASE_URL";
const SELECTION_REDLINE_ENDPOINT = "/redline/selection";
const PROMPT_REDLINE_ENDPOINT = "/redline/prompt";
const OUTPUT_TITLE_SUFFIX = " (Redlined Copy)";
const LEGACY_OUTPUT_TITLE_SUFFIX = " (Redlined MVP)";

// Entry points

function onDocsHomepage() {
  return buildHomeCard_();
}

function openSettingsCard() {
  return buildSettingsCard_();
}

function saveSettings(e) {
  const backendBaseUrl = readTextInput_(e, "backendBaseUrl");

  if (!backendBaseUrl) {
    return buildNotificationResponse_("Enter an HTTPS backend URL first.");
  }

  if (!/^https:\/\//i.test(backendBaseUrl)) {
    return buildNotificationResponse_(
      "Workspace add-ons can only call HTTPS backends. Save an https:// URL.",
    );
  }

  PropertiesService.getUserProperties().setProperty(
    BACKEND_BASE_URL_PROPERTY,
    normalizeBaseUrl_(backendBaseUrl),
  );

  return CardService.newActionResponseBuilder()
    .setNavigation(
      CardService.newNavigation()
        .popToRoot()
        .updateCard(buildHomeCard_("Saved backend URL.")),
    )
    .setNotification(CardService.newNotification().setText("Saved backend URL."))
    .build();
}

function createRedlinedCopy() {
  return runRedlineFlow_({
    mode: "selection",
  });
}

function createPromptRedlinedCopy(e) {
  return runRedlineFlow_({
    mode: "prompt",
    prompt: readTextInput_(e, "redlinePrompt"),
  });
}

// Main flow

function runRedlineFlow_(options) {
  try {
    const backendBaseUrl = requireBackendBaseUrl_();
    const activeDocument = DocumentApp.getActiveDocument();
    const sourceFileId = activeDocument.getId();
    const sourceTitle = activeDocument.getName();
    assertSourceDocumentIsEditable_(sourceTitle);

    const sourceDocxBlob = exportDocumentAsDocx_(sourceFileId, sourceTitle);
    const redlineResponse =
      options.mode === "selection"
        ? requestBackendSelectionRedline_(
            backendBaseUrl,
            sourceDocxBlob,
            sourceTitle,
            getSelectionPayload_(),
          )
        : requestBackendPromptRedline_(
            backendBaseUrl,
            sourceDocxBlob,
            sourceTitle,
            requirePrompt_(options.prompt),
          );

    if (redlineResponse.noChanges) {
      const summary =
        redlineResponse.summary ||
        (options.mode === "selection"
          ? "No changes were generated for the selected text."
          : "No prompt-driven changes were generated.");
      return buildNoChangesResponse_(summary);
    }

    const outputFile = createGoogleDocFromRedlinedBlob_(
      redlineResponse,
      sourceTitle,
    );

    return CardService.newActionResponseBuilder()
      .setNavigation(
        CardService.newNavigation().pushCard(
          buildResultCard_(sourceTitle, outputFile, redlineResponse.summary),
        ),
      )
      .setNotification(
        CardService.newNotification().setText(
          options.mode === "selection"
            ? "Created a redlined copy for the selected text."
            : "Created a prompt-driven redlined copy.",
        ),
      )
      .build();
  } catch (error) {
    return buildNotificationResponse_(
      error && error.message ? error.message : "Unexpected add-on error.",
    );
  }
}

function requireBackendBaseUrl_() {
  const backendBaseUrl = getBackendBaseUrl_();

  if (!backendBaseUrl) {
    throw new Error(
      "Set a public HTTPS backend URL in Settings before running the redline flow.",
    );
  }

  return backendBaseUrl;
}

function requirePrompt_(prompt) {
  if (!prompt) {
    throw new Error(
      "Enter a prompt such as 'negotiate aggressively on behalf of my client'.",
    );
  }

  return prompt;
}

// Cards

function buildHomeCard_(statusMessage) {
  const backendBaseUrl = getBackendBaseUrl_();
  const activeDocument = DocumentApp.getActiveDocument();
  const fileId = activeDocument.getId();
  const fileName = activeDocument.getName();

  return CardService.newCardBuilder()
    .setHeader(
      CardService.newCardHeader()
        .setTitle(APP_NAME)
        .setSubtitle("Selection-based and prompt-driven redlining for Google Docs"),
    )
    .addSection(buildDocumentInfoSection_(fileName, fileId))
    .addSection(buildBackendSection_(backendBaseUrl, statusMessage))
    .addSection(buildModesSection_())
    .setFixedFooter(buildFooter_())
    .build();
}

function buildDocumentInfoSection_(fileName, fileId) {
  return CardService.newCardSection()
    .setHeader("Current document")
    .addWidget(
      CardService.newDecoratedText()
        .setTopLabel("Title")
        .setText(fileName),
    )
    .addWidget(
      CardService.newDecoratedText()
        .setTopLabel("File ID")
        .setText(fileId),
    );
}

function buildBackendSection_(backendBaseUrl, statusMessage) {
  const section = CardService.newCardSection()
    .setHeader("Backend")
    .addWidget(
      CardService.newDecoratedText()
        .setTopLabel("Configured URL")
        .setText(
          backendBaseUrl ||
            "Not configured. Open Settings and save a public HTTPS backend URL.",
        ),
    );

  if (statusMessage) {
    section.addWidget(
      CardService.newTextParagraph().setText(
        `<b>Status</b><br>${escapeHtml_(statusMessage)}`,
      ),
    );
  }

  return section;
}

function buildModesSection_() {
  return CardService.newCardSection()
    .setHeader("Modes")
    .addWidget(
      CardService.newTextParagraph().setText(
        "<b>Selection mode</b> rewrites only the highlighted text inside one paragraph.<br><br>" +
          "<b>Prompt mode</b> generates multiple redline suggestions across the document from a free-form instruction.",
      ),
    )
    .addWidget(
      CardService.newTextButton()
        .setText("Redline selected text")
        .setTextButtonStyle(CardService.TextButtonStyle.FILLED)
        .setOnClickAction(CardService.newAction().setFunctionName("createRedlinedCopy")),
    )
    .addWidget(
      CardService.newTextInput()
        .setFieldName("redlinePrompt")
        .setTitle("Prompt instructions")
        .setHint("Example: negotiate aggressively on behalf of my client"),
    )
    .addWidget(
      CardService.newTextButton()
        .setText("Generate prompt-driven redlines")
        .setOnClickAction(CardService.newAction().setFunctionName("createPromptRedlinedCopy")),
    )
    .addWidget(
      CardService.newTextParagraph().setText(
        "Generated redlined copies are output-only. Always rerun redlines from the original source document.",
      ),
    );
}

function buildFooter_() {
  return CardService.newFixedFooter().setPrimaryButton(
    CardService.newTextButton()
      .setText("Settings")
      .setOnClickAction(CardService.newAction().setFunctionName("openSettingsCard")),
  );
}

function buildSettingsCard_() {
  const backendBaseUrl = getBackendBaseUrl_();

  return CardService.newCardBuilder()
    .setHeader(
      CardService.newCardHeader()
        .setTitle("Settings")
        .setSubtitle("Configure the backend used for DOCX redlining"),
    )
    .addSection(
      CardService.newCardSection()
        .setHeader("Backend settings")
        .addWidget(
          CardService.newTextInput()
            .setFieldName("backendBaseUrl")
            .setTitle("Public HTTPS backend base URL")
            .setHint("Example: https://your-redline-service.example.com")
            .setValue(backendBaseUrl),
        )
        .addWidget(
          CardService.newTextParagraph().setText(
            "Apps Script runs in Google&apos;s cloud, so the add-on cannot call <b>localhost</b>. Use a public HTTPS URL such as Cloud Run or a secure tunnel.",
          ),
        )
        .addWidget(
          CardService.newTextButton()
            .setText("Save")
            .setTextButtonStyle(CardService.TextButtonStyle.FILLED)
            .setOnClickAction(CardService.newAction().setFunctionName("saveSettings")),
        ),
    )
    .build();
}

function buildResultCard_(sourceTitle, outputFile, summary) {
  return CardService.newCardBuilder()
    .setHeader(
      CardService.newCardHeader()
        .setTitle("Redlined copy created")
        .setSubtitle(sourceTitle),
    )
    .addSection(
      CardService.newCardSection()
        .addWidget(
          CardService.newDecoratedText()
            .setTopLabel("Created file")
            .setText(outputFile.name || `${sourceTitle}${OUTPUT_TITLE_SUFFIX}`),
        )
        .addWidget(
          CardService.newTextParagraph().setText(
            `<b>Backend summary</b><br>${escapeHtml_(
              summary ||
                "Created a redlined copy and imported it back into Google Docs.",
            )}`,
          ),
        )
        .addWidget(
          CardService.newTextButton()
            .setText("Open redlined document")
            .setOpenLink(
              CardService.newOpenLink().setUrl(
                `https://docs.google.com/document/d/${outputFile.id}/edit`,
              ),
            ),
        ),
    )
    .build();
}

function buildNoChangesResponse_(summary) {
  return CardService.newActionResponseBuilder()
    .setNavigation(
      CardService.newNavigation().updateCard(buildHomeCard_(summary)),
    )
    .setNotification(CardService.newNotification().setText(summary))
    .build();
}

// Google Docs / Drive helpers

function exportDocumentAsDocx_(fileId, fileName) {
  const token = ScriptApp.getOAuthToken();
  const response = UrlFetchApp.fetch(
    `https://www.googleapis.com/drive/v3/files/${encodeURIComponent(
      fileId,
    )}/export?mimeType=${encodeURIComponent(DOCX_MIME_TYPE)}`,
    {
      method: "get",
      headers: {
        Authorization: `Bearer ${token}`,
      },
      muteHttpExceptions: true,
    },
  );

  if (response.getResponseCode() >= 300) {
    throw new Error(
      `Drive export failed (${response.getResponseCode()}): ${response.getContentText()}`,
    );
  }

  return response.getBlob().setName(`${fileName}.docx`);
}

function createGoogleDocFromRedlinedBlob_(redlineResponse, sourceTitle) {
  if (!redlineResponse || !redlineResponse.docxBase64) {
    throw new Error("Backend response did not include a docxBase64 payload.");
  }

  const docxBlob = Utilities.newBlob(
    Utilities.base64Decode(redlineResponse.docxBase64),
    DOCX_MIME_TYPE,
    redlineResponse.fileName || `${sourceTitle}${OUTPUT_TITLE_SUFFIX}.docx`,
  );

  return Drive.Files.create(
    {
      name: `${sourceTitle}${OUTPUT_TITLE_SUFFIX}`,
      mimeType: GOOGLE_DOC_MIME_TYPE,
    },
    docxBlob,
    {
      fields: "id,name,webViewLink",
    },
  );
}

// Backend requests

function requestBackendSelectionRedline_(
  backendBaseUrl,
  docxBlob,
  sourceTitle,
  selection,
) {
  return postBackendRequest_(
    backendBaseUrl,
    SELECTION_REDLINE_ENDPOINT,
    {
      fileName: `${sourceTitle}.docx`,
      docxBase64: Utilities.base64Encode(docxBlob.getBytes()),
      selection,
    },
  );
}

function requestBackendPromptRedline_(backendBaseUrl, docxBlob, sourceTitle, prompt) {
  return postBackendRequest_(
    backendBaseUrl,
    PROMPT_REDLINE_ENDPOINT,
    {
      fileName: `${sourceTitle}.docx`,
      docxBase64: Utilities.base64Encode(docxBlob.getBytes()),
      prompt,
    },
  );
}

function postBackendRequest_(backendBaseUrl, endpoint, payload) {
  const response = UrlFetchApp.fetch(
    `${normalizeBaseUrl_(backendBaseUrl)}${endpoint}`,
    {
      method: "post",
      contentType: "application/json",
      payload: JSON.stringify(payload),
      muteHttpExceptions: true,
    },
  );

  if (response.getResponseCode() >= 300) {
    throw new Error(
      `Backend request failed (${response.getResponseCode()}): ${response.getContentText()}`,
    );
  }

  return JSON.parse(response.getContentText());
}

// Selection helpers

function getSelectionPayload_() {
  const selection = DocumentApp.getActiveDocument().getSelection();

  if (!selection) {
    throw new Error(
      "Highlight text inside a single paragraph before running selection mode.",
    );
  }

  const rangeElements = selection.getRangeElements();
  let paragraphContainer = null;
  let selectedText = "";

  for (let index = 0; index < rangeElements.length; index += 1) {
    const rangeElement = rangeElements[index];
    const element = rangeElement.getElement();

    if (element.getType() !== DocumentApp.ElementType.TEXT) {
      continue;
    }

    const container = getTextContainer_(element);
    if (!container) {
      throw new Error("Select text inside a paragraph or list item.");
    }

    if (paragraphContainer && paragraphContainer !== container) {
      throw new Error(
        "Selection mode currently supports text from only one paragraph at a time.",
      );
    }

    paragraphContainer = container;
    selectedText += sliceSelectedText_(rangeElement);
  }

  if (!paragraphContainer || !selectedText.trim()) {
    throw new Error(
      "Highlight text inside a single paragraph before running selection mode.",
    );
  }

  const siblingContext = getSiblingParagraphContext_(paragraphContainer);

  return {
    mode: "exact",
    selectedText: normalizeSelectionText_(selectedText),
    paragraphText: normalizeSelectionText_(paragraphContainer.editAsText().getText()),
    previousParagraphText: siblingContext.previousParagraphText,
    nextParagraphText: siblingContext.nextParagraphText,
  };
}

function sliceSelectedText_(rangeElement) {
  const text = rangeElement.getElement().asText().getText();

  if (!text) {
    return "";
  }

  if (!rangeElement.isPartial()) {
    return text;
  }

  return text.substring(
    rangeElement.getStartOffset(),
    rangeElement.getEndOffsetInclusive() + 1,
  );
}

function getTextContainer_(element) {
  let current = element;

  while (current) {
    if (
      current.getType() === DocumentApp.ElementType.PARAGRAPH ||
      current.getType() === DocumentApp.ElementType.LIST_ITEM
    ) {
      return current;
    }

    current = current.getParent();
  }

  return null;
}

function getSiblingParagraphContext_(container) {
  const parent = container.getParent();

  if (!parent || !parent.getChildIndex) {
    return {
      previousParagraphText: "",
      nextParagraphText: "",
    };
  }

  const index = parent.getChildIndex(container);

  return {
    previousParagraphText: findSiblingParagraphText_(parent, index, -1),
    nextParagraphText: findSiblingParagraphText_(parent, index, 1),
  };
}

function findSiblingParagraphText_(parent, startIndex, step) {
  for (
    let index = startIndex + step;
    index >= 0 && index < parent.getNumChildren();
    index += step
  ) {
    const child = parent.getChild(index);
    if (
      child.getType() === DocumentApp.ElementType.PARAGRAPH ||
      child.getType() === DocumentApp.ElementType.LIST_ITEM
    ) {
      return normalizeSelectionText_(child.editAsText().getText());
    }
  }

  return "";
}

// Shared helpers

function assertSourceDocumentIsEditable_(title) {
  const normalizedTitle = String(title || "");
  if (
    normalizedTitle.includes(OUTPUT_TITLE_SUFFIX) ||
    normalizedTitle.includes(LEGACY_OUTPUT_TITLE_SUFFIX)
  ) {
    throw new Error(
      "Use the original source document for new redlines. Generated redlined copies are output-only.",
    );
  }
}

function getBackendBaseUrl_() {
  return normalizeBaseUrl_(
    PropertiesService.getUserProperties().getProperty(BACKEND_BASE_URL_PROPERTY) ||
      "",
  );
}

function normalizeBaseUrl_(value) {
  return String(value || "").trim().replace(/\/+$/, "");
}

function normalizeSelectionText_(value) {
  return String(value || "")
    .replace(/\r\n/g, "\n")
    .replace(/\r/g, "\n")
    .trim();
}

function readTextInput_(e, fieldName) {
  const commonFormInputs =
    e &&
    e.commonEventObject &&
    e.commonEventObject.formInputs &&
    e.commonEventObject.formInputs[fieldName];

  if (
    commonFormInputs &&
    commonFormInputs.stringInputs &&
    commonFormInputs.stringInputs.value &&
    commonFormInputs.stringInputs.value.length
  ) {
    return String(commonFormInputs.stringInputs.value[0]).trim();
  }

  if (e && e.formInput && typeof e.formInput[fieldName] === "string") {
    return e.formInput[fieldName].trim();
  }

  return "";
}

function buildNotificationResponse_(message) {
  return CardService.newActionResponseBuilder()
    .setNotification(CardService.newNotification().setText(message))
    .build();
}

function escapeHtml_(value) {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}
