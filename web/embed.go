// Package web embeds the built frontend (web/dist) into the Go binary.
// Run `npm run build` inside web/ to replace the placeholder page with the real app.
package web

import (
	"embed"
	"io/fs"
)

//go:embed all:dist
var dist embed.FS

// FS returns the built frontend rooted at dist/.
func FS() (fs.FS, error) { return fs.Sub(dist, "dist") }
