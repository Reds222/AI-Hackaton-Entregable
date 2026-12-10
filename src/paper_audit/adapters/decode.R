# This adapter emits bounded tabular previews from explicitly supported R objects.
# It runs only under the Docker executor; no package or article script is loaded.
options(warn = 1, width = 200)
before <- new.env(parent = emptyenv())
path <- "/input/asset.rdata"
names_loaded <- tryCatch(load(path, envir = before), error = function(e) NULL)
if (is.null(names_loaded)) {
  before[["(unnamed)"]] <- readRDS(path)
  names_loaded <- "(unnamed)"
}
hex <- function(x) paste(format(charToRaw(enc2utf8(x))), collapse = "")
emit <- function(value, name) {
  if (!is.data.frame(value) && !is.matrix(value)) return(invisible(NULL))
  rows <- nrow(value)
  columns <- ncol(value)
  if (is.null(colnames(value)) || rows > 10000L || columns > 200L ||
      rows * columns > 10000L || anyDuplicated(colnames(value))) return(invisible(NULL))
  if (is.matrix(value)) value <- as.data.frame(value, stringsAsFactors = FALSE)
  if (!all(vapply(value, function(c) is.atomic(c) && !is.object(c) &&
                    !is.complex(c) && !is.raw(c), logical(1)))) return(invisible(NULL))
  types <- vapply(value, function(c) if (is.numeric(c)) "n" else "s", character(1))
  cat("OBJECT\t", hex(name), "\t", rows, "\t", paste(types, collapse = ""), "\t",
      paste(vapply(colnames(value), hex, character(1)), collapse = ","), "\n", sep = "")
  for (index in seq_len(rows)) {
    values <- vapply(value, function(column) {
      datum <- column[[index]]
      if (is.na(datum)) "-" else hex(as.character(datum))
    }, character(1))
    cat("ROW\t", paste(values, collapse = ","), "\n", sep = "")
  }
}
for (name in head(names_loaded, 25L)) {
  value <- get(name, envir = before, inherits = FALSE)
  emit(value, name)
  if (is.list(value) && !is.object(value) && !is.null(names(value))) {
    children <- intersect(names(value), head(names(value), 25L))
    for (child in children) emit(value[[child]], paste(name, child, sep = "$"))
  }
}
