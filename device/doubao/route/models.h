/* Model numbers are menu identifiers. Only the dispatcher publishes the
 * selection. User text never supplies a key path, event type or endpoint. */
static int lx06_models_valid(const char *s) {
    if (!*s) return 0;
    for (; *s; s++)
        if (*s < '1' || *s > '6' || strchr(s+1, *s)) return 0;
    return 1;
}

/* An unqualified question uses the first text provider. An explicit invocation
 * must match an enabled provider. A disabled name stays with the stock router. */
static enum lx06_intent lx06_pick(const char *text, const char *models, const char **tag) {
    static const char *const names[] = {"deepseek", "minimax", "glm", "kimi"};
    static const char *const tags[] = {"LX06_TEXT1", "LX06_TEXT2", "LX06_TEXT3", "LX06_TEXT4"};
    enum lx06_intent result = STOCK;
    *tag = NULL;
    for (; *models; models++) {
        if (*models < '1' || *models > '4') continue;
        int n = *models - '1';
        enum lx06_intent choice = lx06_classify(text, names[n], n == 0);
        if (!*tag || choice == NAMED) {
            *tag = tags[n];
            result = choice;
        }
        if (choice == NAMED) break;
    }
    return result;
}
