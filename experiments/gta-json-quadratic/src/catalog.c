/* Load a shop catalog JSON the way the article found GTA Online doing it,
 * and the way it can be fixed. One source, two switches (set with -D):
 *
 *   PARSE = 0  sscanf() is handed the whole rest of the 10 MB text at every token
 *              (glibc's sscanf measures the string it gets, so each call walks
 *              to the end of the file)
 *   PARSE = 1  sscanf() is handed a short copy of the next few bytes instead
 *              (same parser, same sscanf calls; only the length it sees changes)
 *   DEDUP = 0  before each insert, compare the new key's hash with every item so far
 *   DEDUP = 1  same check, through a hash table
 *   DEDUP = 2  control: like 0 but walks the list newest-first (looks smarter,
 *              does the same work because no key is ever a duplicate)
 *
 *   catalog <file.json>   prints items, checksum and the work counters
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#ifndef PARSE
#define PARSE 0
#endif
#ifndef DEDUP
#define DEDUP 0
#endif

typedef struct { uint32_t hash; uint32_t price; const char *key; } Item;

static Item *items;
static size_t n_items, cap_items;
static uint64_t n_compare;     /* hash comparisons in the duplicate check */
static uint64_t n_sscanf;      /* sscanf calls */
static uint64_t bytes_measured; /* sum of the lengths of the strings given to sscanf */

/* Jenkins one-at-a-time, the hash family GTA uses for its keys */
static uint32_t joaat(const char *s) {
    uint32_t h = 0;
    for (; *s; s++) { h += (unsigned char)*s; h += h << 10; h ^= h >> 6; }
    h += h << 3; h ^= h >> 11; h += h << 15;
    return h;
}

/* ---- duplicate check ---------------------------------------------------- */
#if DEDUP == 1
static uint32_t *table; /* index + 1, 0 = empty */
static size_t table_mask;
static int seen(uint32_t h) {
    size_t i = h & table_mask;
    while (table[i]) {
        n_compare++;
        if (items[table[i] - 1].hash == h) return 1;
        i = (i + 1) & table_mask;
    }
    table[i] = (uint32_t)n_items + 1; /* the slot the new item will take */
    return 0;
}
#else
static int seen(uint32_t h) {
#if DEDUP == 2
    for (size_t i = n_items; i-- > 0;) {
#else
    for (size_t i = 0; i < n_items; i++) {
#endif
        n_compare++;
        if (items[i].hash == h) return 1;
    }
    return 0;
}
#endif

static void insert(const char *key, uint32_t price) {
    uint32_t h = joaat(key);
    if (seen(h)) return;
    if (n_items == cap_items) {
        cap_items = cap_items ? cap_items * 2 : 1024;
        items = realloc(items, cap_items * sizeof *items);
    }
    items[n_items++] = (Item){h, price, strdup(key)};
}

/* ---- tokenizer ---------------------------------------------------------- */
static const char *end;

#if PARSE == 0
/* Before: the string handed to sscanf runs to the end of the file. */
static const char *arg(const char *p) {
    n_sscanf++;
    bytes_measured += (uint64_t)(end - p);
    return p;
}
#else
/* After: hand sscanf a short NUL-terminated copy. Every token in this
 * catalog is far shorter than the window; longer ones are rejected below. */
#define WINDOW 512
static char window[WINDOW + 1];
static const char *arg(const char *p) {
    size_t len = (size_t)(end - p) < WINDOW ? (size_t)(end - p) : WINDOW;
    memcpy(window, p, len);
    window[len] = 0;
    n_sscanf++;
    bytes_measured += len;
    return window;
}
#endif

enum { T_EOF, T_PUNCT, T_STRING, T_NUMBER, T_WORD };
typedef struct { int type; char c; char str[256]; double num; } Token;

/* Punctuation and whitespace are read by hand; every value (string, number,
 * true/false/null) goes through sscanf, which is where the time goes in Before. */
static int next(const char **pp, Token *t) {
    const char *p = *pp;
    int n = 0;
    while (*p == ' ' || *p == '\n' || *p == '\t' || *p == '\r') p++;
    char c = *p;
    if (!c) return t->type = T_EOF;
    if (c == '"') {
        p++;
        t->str[0] = 0;
        sscanf(arg(p), "%255[^\"]%n", t->str, &n);
        if (p[n] != '"') { fprintf(stderr, "string too long or unterminated\n"); exit(2); }
        p += n + 1;
        t->type = T_STRING;
    } else if (c == '-' || (c >= '0' && c <= '9')) {
        sscanf(arg(p), "%lf%n", &t->num, &n);
        p += n;
        t->type = T_NUMBER;
    } else if (c >= 'a' && c <= 'z') {
        sscanf(arg(p), "%15[a-z]%n", t->str, &n);
        p += n;
        t->type = T_WORD;
    } else {
        p++;
        t->c = c;
        t->type = T_PUNCT;
    }
    if (n == 0 && t->type != T_PUNCT && t->type != T_STRING) { fprintf(stderr, "bad token\n"); exit(2); }
    *pp = p;
    return t->type;
}

/* Walk the whole document; every object at depth 3 ({ -> "items" [ -> {) is an item. */
static void load(const char *text) {
    const char *p = text;
    Token t;
    int depth = 0, want = 0; /* want: 1 = next string is the key, 2 = next number is the price */
    char key[256] = "";
    uint32_t price = 0;
    char last[256] = "";
    while (next(&p, &t) != T_EOF) {
        if (t.type == T_PUNCT) {
            if (t.c == '{' || t.c == '[') {
                depth++;
                if (depth == 3) { key[0] = 0; price = 0; }
            } else if (t.c == '}' || t.c == ']') {
                if (depth == 3 && t.c == '}' && key[0]) insert(key, price);
                depth--;
            } else if (t.c == ':' && depth == 3) {
                want = !strcmp(last, "key") ? 1 : !strcmp(last, "price") ? 2 : 0;
                continue;
            }
            want = 0;
        } else if (t.type == T_STRING) {
            if (want == 1) strcpy(key, t.str);
            strcpy(last, t.str);
            want = 0;
        } else if (t.type == T_NUMBER) {
            if (want == 2) price = (uint32_t)t.num;
            want = 0;
        }
    }
}

int main(int argc, char **argv) {
    if (argc != 2) { fprintf(stderr, "usage: %s file.json\n", argv[0]); return 2; }
    FILE *f = fopen(argv[1], "rb");
    if (!f) { perror(argv[1]); return 1; }
    fseek(f, 0, SEEK_END);
    long size = ftell(f);
    fseek(f, 0, SEEK_SET);
    char *text = malloc((size_t)size + 1);
    if (fread(text, 1, (size_t)size, f) != (size_t)size) { perror("read"); return 1; }
    text[size] = 0;
    fclose(f);
    end = text + size;
#if DEDUP == 1
    size_t slots = 1;
    while (slots < (size_t)size / 64) slots <<= 1; /* > 2x the item count for this catalog */
    table = calloc(slots, sizeof *table);
    table_mask = slots - 1;
#endif

    struct timespec t0, t1;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    load(text);
    clock_gettime(CLOCK_MONOTONIC, &t1);

    uint64_t sum = 0;
    for (size_t i = 0; i < n_items; i++) sum = sum * 31 + items[i].hash + items[i].price;
    printf("{\"parse\":%d,\"dedup\":%d,\"bytes\":%ld,\"items\":%zu,\"checksum\":\"%016llx\","
           "\"compares\":%llu,\"sscanf_calls\":%llu,\"bytes_measured\":%llu,\"load_s\":%.6f}\n",
           PARSE, DEDUP, size, n_items, (unsigned long long)sum, (unsigned long long)n_compare,
           (unsigned long long)n_sscanf, (unsigned long long)bytes_measured,
           (double)(t1.tv_sec - t0.tv_sec) + (double)(t1.tv_nsec - t0.tv_nsec) / 1e9);
    return 0;
}
