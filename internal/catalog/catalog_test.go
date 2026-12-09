package catalog_test

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"

	"pos-lite/internal/catalog"
	"pos-lite/internal/db"
	"pos-lite/migrations"
)

func setup(t *testing.T) (*httptest.Server, func(string, string, string) (int, []byte)) {
	t.Helper()
	d, err := db.Open(filepath.Join(t.TempDir(), "t.db"))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { d.Close() })
	if err := db.Migrate(d, migrations.FS); err != nil {
		t.Fatal(err)
	}
	mux := http.NewServeMux()
	(&catalog.Service{DB: d}).Routes(mux)
	srv := httptest.NewServer(mux)
	t.Cleanup(srv.Close)
	do := func(method, path, body string) (int, []byte) {
		req, _ := http.NewRequest(method, srv.URL+path, strings.NewReader(body))
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer resp.Body.Close()
		var buf strings.Builder
		b := make([]byte, 4096)
		for {
			n, e := resp.Body.Read(b)
			buf.Write(b[:n])
			if e != nil {
				break
			}
		}
		return resp.StatusCode, []byte(buf.String())
	}
	return srv, do
}

func TestSeededCatalogAndNullPrice(t *testing.T) {
	_, do := setup(t)
	code, body := do("GET", "/api/products", "")
	var ps []catalog.Product
	json.Unmarshal(body, &ps)
	if code != 200 || len(ps) != 4 {
		t.Fatalf("code %d, %d products", code, len(ps))
	}
	for _, p := range ps {
		if p.Name == "Serabi" && (p.Price == nil || *p.Price != 7000) {
			t.Fatalf("Serabi price wrong: %v", p.Price)
		}
		if p.Name == "Aqua" && p.Price != nil {
			t.Fatalf("unknown price must stay nil, got %v", *p.Price)
		}
	}
}

func TestProductValidationAndOwnership(t *testing.T) {
	_, do := setup(t)
	if c, _ := do("POST", "/api/products", `{"name":"X","ownership":"MINE","active":true}`); c != 400 {
		t.Fatalf("bad ownership: %d", c)
	}
	if c, _ := do("POST", "/api/products", `{"name":"X","ownership":"OWN","price":-1,"active":true}`); c != 400 {
		t.Fatalf("negative price: %d", c)
	}
	if c, _ := do("POST", "/api/products", `{"name":"Serabi","ownership":"THIRD_PARTY","price":7000,"active":true}`); c != 201 {
		t.Fatalf("third-party Serabi should be allowed: %d", c)
	}
	if c, _ := do("POST", "/api/products", `{"name":"serabi","ownership":"OWN","active":true}`); c != 409 {
		t.Fatalf("duplicate own Serabi should conflict: %d", c)
	}
}

func TestPriceChangeAndInactiveHidden(t *testing.T) {
	_, do := setup(t)
	_, body := do("GET", "/api/products", "")
	var ps []catalog.Product
	json.Unmarshal(body, &ps)
	id := ps[0].ID
	if c, _ := do("PUT", "/api/products/"+id, `{"name":"Serabi","ownership":"OWN","price":8000,"allows_toppings":true,"active":false}`); c != 200 {
		t.Fatalf("update: %d", c)
	}
	_, body = do("GET", "/api/products", "")
	json.Unmarshal(body, &ps)
	if len(ps) != 3 {
		t.Fatalf("inactive product should be hidden, got %d", len(ps))
	}
	_, body = do("GET", "/api/products?include_inactive=1", "")
	json.Unmarshal(body, &ps)
	if len(ps) != 4 {
		t.Fatalf("include_inactive should show 4, got %d", len(ps))
	}
	if c, _ := do("PUT", "/api/products/nope", `{"name":"A","ownership":"OWN","active":true}`); c != 404 {
		t.Fatalf("missing id: %d", c)
	}
}

func TestDeviceRegisterIsStable(t *testing.T) {
	_, do := setup(t)
	c, body := do("POST", "/api/devices/register", `{"name":"Kasir HP"}`)
	var d catalog.Device
	json.Unmarshal(body, &d)
	if c != 201 || d.ID == "" || d.Name != "Kasir HP" {
		t.Fatalf("register: %d %+v", c, d)
	}
	c, body = do("POST", "/api/devices/register", `{"id":"`+d.ID+`"}`)
	var d2 catalog.Device
	json.Unmarshal(body, &d2)
	if c != 200 || d2.ID != d.ID {
		t.Fatalf("re-register should return same device: %d %+v", c, d2)
	}
	if c, _ := do("PUT", "/api/devices/"+d.ID, `{"name":"Kasir 2","active":false}`); c != 200 {
		t.Fatalf("rename: %d", c)
	}
}

func TestToppingsSeed(t *testing.T) {
	_, do := setup(t)
	_, body := do("GET", "/api/toppings", "")
	var ts []catalog.Topping
	json.Unmarshal(body, &ts)
	if len(ts) != 6 {
		t.Fatalf("want 6 toppings got %d", len(ts))
	}
}
