// Command server runs the POS Lite backend (standalone or local-server mode) and serves the web app.
package main

import (
	"flag"
	"io/fs"
	"log"
	"net/http"
	"path"
	"strings"
	_ "time/tzdata" // embed the IANA time zone database so Asia/Jakarta works on any device

	"pos-lite/internal/catalog"
	"pos-lite/internal/db"
	"pos-lite/internal/httpx"
	"pos-lite/migrations"
	"pos-lite/web"
)

// spaHandler serves files from the built frontend and falls back to index.html for app routes.
func spaHandler(fsys fs.FS) http.Handler {
	files := http.FileServer(http.FS(fsys))
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		p := strings.TrimPrefix(path.Clean("/"+r.URL.Path), "/")
		if p != "" {
			if _, err := fs.Stat(fsys, p); err != nil {
				r.URL.Path = "/"
			}
		}
		files.ServeHTTP(w, r)
	})
}

func main() {
	addr := flag.String("addr", ":8080", "listen address (use 0.0.0.0:8080 so other devices on the Wi-Fi can connect)")
	dbPath := flag.String("db", "pos-lite.db", "SQLite database file")
	flag.Parse()

	d, err := db.Open(*dbPath)
	if err != nil {
		log.Fatalf("open db: %v", err)
	}
	defer d.Close()
	if err := db.Migrate(d, migrations.FS); err != nil {
		log.Fatalf("migrate: %v", err)
	}

	static, err := web.FS()
	if err != nil {
		log.Fatalf("frontend: %v", err)
	}

	mux := http.NewServeMux()
	mux.HandleFunc("GET /api/health", func(w http.ResponseWriter, r *http.Request) {
		httpx.JSON(w, 200, map[string]string{"status": "ok"})
	})
	(&catalog.Service{DB: d}).Routes(mux)
	mux.HandleFunc("/api/", func(w http.ResponseWriter, r *http.Request) {
		httpx.Error(w, http.StatusNotFound, "unknown API endpoint")
	})
	mux.Handle("/", spaHandler(static))

	log.Printf("POS Lite listening on %s (db: %s)", *addr, *dbPath)
	log.Fatal(http.ListenAndServe(*addr, mux))
}
