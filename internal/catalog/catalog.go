// Package catalog implements M1: products, toppings, payment methods and devices.
// All values are configuration data; nothing is hardcoded here.
package catalog

import (
	"database/sql"
	"errors"
	"net/http"
	"strings"

	"pos-lite/internal/httpx"
	"pos-lite/internal/ids"
)

type Service struct{ DB *sql.DB }

const now = `strftime('%Y-%m-%dT%H:%M:%fZ','now')`

func (s *Service) Routes(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/products", s.listProducts)
	mux.HandleFunc("POST /api/products", s.createProduct)
	mux.HandleFunc("PUT /api/products/{id}", s.updateProduct)
	mux.HandleFunc("GET /api/toppings", s.listToppings)
	mux.HandleFunc("POST /api/toppings", s.createTopping)
	mux.HandleFunc("PUT /api/toppings/{id}", s.updateTopping)
	mux.HandleFunc("GET /api/payment-methods", s.listMethods)
	mux.HandleFunc("POST /api/payment-methods", s.createMethod)
	mux.HandleFunc("PUT /api/payment-methods/{id}", s.updateMethod)
	mux.HandleFunc("GET /api/devices", s.listDevices)
	mux.HandleFunc("POST /api/devices/register", s.registerDevice)
	mux.HandleFunc("PUT /api/devices/{id}", s.updateDevice)
}

func includeInactive(r *http.Request) bool { return r.URL.Query().Get("include_inactive") == "1" }

func b2i(b bool) int {
	if b {
		return 1
	}
	return 0
}

// finish writes the response for a write operation.
func finish(w http.ResponseWriter, res sql.Result, err error, okStatus int, body any) {
	switch {
	case httpx.IsUnique(err):
		httpx.Error(w, http.StatusConflict, "a record with this name already exists")
	case err != nil:
		httpx.Error(w, http.StatusInternalServerError, "database error")
	default:
		if res != nil {
			if n, _ := res.RowsAffected(); n == 0 {
				httpx.Error(w, http.StatusNotFound, "not found")
				return
			}
		}
		httpx.JSON(w, okStatus, body)
	}
}

// ---------- products ----------

type Product struct {
	ID             string `json:"id"`
	Name           string `json:"name"`
	Ownership      string `json:"ownership"` // OWN | THIRD_PARTY
	Price          *int64 `json:"price"`     // nil = not set yet (never treated as 0)
	AllowsToppings bool   `json:"allows_toppings"`
	TracksStock    bool   `json:"tracks_stock"`
	// TracksProduction: portions of this product go through the production queue (M5).
	TracksProduction bool `json:"tracks_production"`
	Active         bool   `json:"active"`
	SortOrder      int    `json:"sort_order"`
}

func (p *Product) validate() error {
	p.Name = strings.TrimSpace(p.Name)
	if p.Name == "" {
		return errors.New("name is required")
	}
	if p.Ownership != "OWN" && p.Ownership != "THIRD_PARTY" {
		return errors.New("ownership must be OWN or THIRD_PARTY")
	}
	if p.Price != nil && *p.Price < 0 {
		return errors.New("price must not be negative")
	}
	return nil
}

func (s *Service) listProducts(w http.ResponseWriter, r *http.Request) {
	q := `SELECT id,name,ownership,price,allows_toppings,tracks_stock,tracks_production,active,sort_order FROM products`
	if !includeInactive(r) {
		q += ` WHERE active = 1`
	}
	rows, err := s.DB.Query(q + ` ORDER BY sort_order, name`)
	if err != nil {
		httpx.Error(w, 500, "database error")
		return
	}
	defer rows.Close()
	out := []Product{}
	for rows.Next() {
		var p Product
		if err := rows.Scan(&p.ID, &p.Name, &p.Ownership, &p.Price, &p.AllowsToppings, &p.TracksStock, &p.TracksProduction, &p.Active, &p.SortOrder); err != nil {
			httpx.Error(w, 500, "database error")
			return
		}
		out = append(out, p)
	}
	httpx.JSON(w, 200, out)
}

func (s *Service) createProduct(w http.ResponseWriter, r *http.Request) {
	var p Product
	if err := httpx.Decode(r, &p); err != nil {
		httpx.Error(w, 400, "invalid JSON")
		return
	}
	if err := p.validate(); err != nil {
		httpx.Error(w, 400, err.Error())
		return
	}
	p.ID = ids.New()
	_, err := s.DB.Exec(`INSERT INTO products (id,name,ownership,price,allows_toppings,tracks_stock,tracks_production,active,sort_order)
		VALUES (?,?,?,?,?,?,?,?,?)`, p.ID, p.Name, p.Ownership, p.Price, b2i(p.AllowsToppings), b2i(p.TracksStock), b2i(p.TracksProduction), b2i(p.Active), p.SortOrder)
	finish(w, nil, err, 201, p)
}

// updateProduct replaces all editable fields. Existing orders are unaffected
// because orders will store price snapshots (M3).
func (s *Service) updateProduct(w http.ResponseWriter, r *http.Request) {
	var p Product
	if err := httpx.Decode(r, &p); err != nil {
		httpx.Error(w, 400, "invalid JSON")
		return
	}
	if err := p.validate(); err != nil {
		httpx.Error(w, 400, err.Error())
		return
	}
	p.ID = r.PathValue("id")
	res, err := s.DB.Exec(`UPDATE products SET name=?,ownership=?,price=?,allows_toppings=?,tracks_stock=?,tracks_production=?,active=?,sort_order=?,updated_at=`+now+` WHERE id=?`,
		p.Name, p.Ownership, p.Price, b2i(p.AllowsToppings), b2i(p.TracksStock), b2i(p.TracksProduction), b2i(p.Active), p.SortOrder, p.ID)
	finish(w, res, err, 200, p)
}

// ---------- toppings ----------

type Topping struct {
	ID              string `json:"id"`
	Name            string `json:"name"`
	AdditionalPrice int64  `json:"additional_price"`
	TracksStock     bool   `json:"tracks_stock"`
	Active          bool   `json:"active"`
	SortOrder       int    `json:"sort_order"`
}

func (t *Topping) validate() error {
	t.Name = strings.TrimSpace(t.Name)
	if t.Name == "" {
		return errors.New("name is required")
	}
	if t.AdditionalPrice < 0 {
		return errors.New("additional_price must not be negative")
	}
	return nil
}

func (s *Service) listToppings(w http.ResponseWriter, r *http.Request) {
	q := `SELECT id,name,additional_price,tracks_stock,active,sort_order FROM toppings`
	if !includeInactive(r) {
		q += ` WHERE active = 1`
	}
	rows, err := s.DB.Query(q + ` ORDER BY sort_order, name`)
	if err != nil {
		httpx.Error(w, 500, "database error")
		return
	}
	defer rows.Close()
	out := []Topping{}
	for rows.Next() {
		var t Topping
		if err := rows.Scan(&t.ID, &t.Name, &t.AdditionalPrice, &t.TracksStock, &t.Active, &t.SortOrder); err != nil {
			httpx.Error(w, 500, "database error")
			return
		}
		out = append(out, t)
	}
	httpx.JSON(w, 200, out)
}

func (s *Service) createTopping(w http.ResponseWriter, r *http.Request) {
	var t Topping
	if err := httpx.Decode(r, &t); err != nil {
		httpx.Error(w, 400, "invalid JSON")
		return
	}
	if err := t.validate(); err != nil {
		httpx.Error(w, 400, err.Error())
		return
	}
	t.ID = ids.New()
	_, err := s.DB.Exec(`INSERT INTO toppings (id,name,additional_price,tracks_stock,active,sort_order) VALUES (?,?,?,?,?,?)`,
		t.ID, t.Name, t.AdditionalPrice, b2i(t.TracksStock), b2i(t.Active), t.SortOrder)
	finish(w, nil, err, 201, t)
}

func (s *Service) updateTopping(w http.ResponseWriter, r *http.Request) {
	var t Topping
	if err := httpx.Decode(r, &t); err != nil {
		httpx.Error(w, 400, "invalid JSON")
		return
	}
	if err := t.validate(); err != nil {
		httpx.Error(w, 400, err.Error())
		return
	}
	t.ID = r.PathValue("id")
	res, err := s.DB.Exec(`UPDATE toppings SET name=?,additional_price=?,tracks_stock=?,active=?,sort_order=?,updated_at=`+now+` WHERE id=?`,
		t.Name, t.AdditionalPrice, b2i(t.TracksStock), b2i(t.Active), t.SortOrder, t.ID)
	finish(w, res, err, 200, t)
}

// ---------- payment methods ----------

type PaymentMethod struct {
	ID        string `json:"id"`
	Name      string `json:"name"`
	Active    bool   `json:"active"`
	SortOrder int    `json:"sort_order"`
}

func (m *PaymentMethod) validate() error {
	m.Name = strings.TrimSpace(m.Name)
	if m.Name == "" {
		return errors.New("name is required")
	}
	return nil
}

func (s *Service) listMethods(w http.ResponseWriter, r *http.Request) {
	q := `SELECT id,name,active,sort_order FROM payment_methods`
	if !includeInactive(r) {
		q += ` WHERE active = 1`
	}
	rows, err := s.DB.Query(q + ` ORDER BY sort_order, name`)
	if err != nil {
		httpx.Error(w, 500, "database error")
		return
	}
	defer rows.Close()
	out := []PaymentMethod{}
	for rows.Next() {
		var m PaymentMethod
		if err := rows.Scan(&m.ID, &m.Name, &m.Active, &m.SortOrder); err != nil {
			httpx.Error(w, 500, "database error")
			return
		}
		out = append(out, m)
	}
	httpx.JSON(w, 200, out)
}

func (s *Service) createMethod(w http.ResponseWriter, r *http.Request) {
	var m PaymentMethod
	if err := httpx.Decode(r, &m); err != nil {
		httpx.Error(w, 400, "invalid JSON")
		return
	}
	if err := m.validate(); err != nil {
		httpx.Error(w, 400, err.Error())
		return
	}
	m.ID = ids.New()
	_, err := s.DB.Exec(`INSERT INTO payment_methods (id,name,active,sort_order) VALUES (?,?,?,?)`, m.ID, m.Name, b2i(m.Active), m.SortOrder)
	finish(w, nil, err, 201, m)
}

func (s *Service) updateMethod(w http.ResponseWriter, r *http.Request) {
	var m PaymentMethod
	if err := httpx.Decode(r, &m); err != nil {
		httpx.Error(w, 400, "invalid JSON")
		return
	}
	if err := m.validate(); err != nil {
		httpx.Error(w, 400, err.Error())
		return
	}
	m.ID = r.PathValue("id")
	res, err := s.DB.Exec(`UPDATE payment_methods SET name=?,active=?,sort_order=?,updated_at=`+now+` WHERE id=?`, m.Name, b2i(m.Active), m.SortOrder, m.ID)
	finish(w, res, err, 200, m)
}

// ---------- devices ----------

type Device struct {
	ID     string `json:"id"`
	Name   string `json:"name"`
	Active bool   `json:"active"`
}

func (s *Service) listDevices(w http.ResponseWriter, r *http.Request) {
	rows, err := s.DB.Query(`SELECT id,name,active FROM devices ORDER BY created_at`)
	if err != nil {
		httpx.Error(w, 500, "database error")
		return
	}
	defer rows.Close()
	out := []Device{}
	for rows.Next() {
		var d Device
		if err := rows.Scan(&d.ID, &d.Name, &d.Active); err != nil {
			httpx.Error(w, 500, "database error")
			return
		}
		out = append(out, d)
	}
	httpx.JSON(w, 200, out)
}

// registerDevice: with a known id it returns the existing device; otherwise it
// creates a new device with a server-generated UUID. The client stores the id.
func (s *Service) registerDevice(w http.ResponseWriter, r *http.Request) {
	var in struct {
		ID   string `json:"id"`
		Name string `json:"name"`
	}
	if err := httpx.Decode(r, &in); err != nil {
		httpx.Error(w, 400, "invalid JSON")
		return
	}
	if in.ID != "" {
		var d Device
		err := s.DB.QueryRow(`SELECT id,name,active FROM devices WHERE id=?`, in.ID).Scan(&d.ID, &d.Name, &d.Active)
		if err == nil {
			httpx.JSON(w, 200, d)
			return
		}
		if !errors.Is(err, sql.ErrNoRows) {
			httpx.Error(w, 500, "database error")
			return
		}
	}
	d := Device{ID: ids.New(), Name: strings.TrimSpace(in.Name), Active: true}
	if d.Name == "" {
		d.Name = "Device " + d.ID[:4]
	}
	_, err := s.DB.Exec(`INSERT INTO devices (id,name,active) VALUES (?,?,1)`, d.ID, d.Name)
	finish(w, nil, err, 201, d)
}

func (s *Service) updateDevice(w http.ResponseWriter, r *http.Request) {
	var d Device
	if err := httpx.Decode(r, &d); err != nil {
		httpx.Error(w, 400, "invalid JSON")
		return
	}
	d.Name = strings.TrimSpace(d.Name)
	if d.Name == "" {
		httpx.Error(w, 400, "name is required")
		return
	}
	d.ID = r.PathValue("id")
	res, err := s.DB.Exec(`UPDATE devices SET name=?,active=?,updated_at=`+now+` WHERE id=?`, d.Name, b2i(d.Active), d.ID)
	finish(w, res, err, 200, d)
}
