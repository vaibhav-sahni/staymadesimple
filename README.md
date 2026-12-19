# 🏠 XOOMS - Premium Property Rental Platform

Welcome to **XOOMS** – your gateway to verified, premium rental properties worldwide. We're bridging the gap between premium rental expectations and reality by offering verified living standards [...]

![XOOMS](https://img.shields.io/badge/XOOMS-Premium%20Rentals-brightgreen)
![Status](https://img.shields.io/badge/Status-Active-blue)

<div align="center">

![Hero Image](readme_assets/xoom1.png)

| ![Screenshot 1](readme_assets/xoom1.png) | ![Screenshot 2](readme_assets/xoom2.png) |
|:---:|:---:|
| ![Screenshot 3](readme_assets/xoom3.png) | ![Screenshot 4](readme_assets/xoom4.png) |

</div>

## Project Overview

XOOMS is a comprehensive property rental platform designed for both property owners and renters. Whether you're looking to book your next premium stay or manage a global property portfolio, XOOMS [...]

**Verified Living Standards** • **Global Properties** • **Easy Management**

---

## What is XOOMS?

XOOMS is a modern web application that connects property owners with renters seeking verified, premium accommodations. The platform handles everything from property listing and verification to boo[...]

### For Property Owners
- **Showcase Your Properties**: Upload beautiful photos and detailed descriptions of your properties
- **Manage Listings**: Update availability, pricing, and property details from your dashboard
- **Verification Process**: Get your properties verified to build trust with renters
- **Booking Management**: Track bookings, manage inquiries, and communicate with renters
- **Global Reach**: List properties in multiple locations and attract international renters

### For Renters
- **Search with Ease**: Find properties by location, dates, and property type
- **Verified Quality**: All properties are verified to ensure premium standards
- **Secure Booking**: Book your stay with confidence through our secure platform
- **User Profile**: Create an account and manage your bookings and preferences

### For Admins
- **Platform Management**: Monitor all properties and user accounts
- **Verification Control**: Review and verify new property listings
- **User Management**: Manage user accounts and permissions
- **Quality Assurance**: Ensure all properties meet platform standards
- **Analytics & Reporting**: Track platform metrics and user activity

---

## How the Platform Works

### For Property Owners

**1. Create an Account**
- Complete your profile with contact information

**2. Add a Property**
- Click "Add Property" from your dashboard
- Fill in property details (location, amenities, description)
- Upload high-quality photos of your property
- Set pricing and availability calendar
- Submit for verification

**3. Property Verification**
- Admin team reviews your property details
- Property is checked for quality standards
- Photos are verified for authenticity
- Once approved, your property goes live on the platform

**4. Manage Bookings**
- View incoming booking requests
- Communicate with potential renters
- Accept or decline bookings
- Track confirmed reservations
- Manage cancellations if needed

### For Renters

**1. Create Your Account**
- Sign up with email and password
- Complete your profile

**2. Search for Properties**
- Use the search bar to find properties by location
- Filter by dates you need to stay
- Browse verified properties with photos and reviews
- View property details, amenities, and host information

**3. Book Your Stay**
- Select your check-in and check-out dates
- Review the total price and terms
- Access property information and owner contact details

**4. Enjoy Your Stay**
- Check-in at the property
- Enjoy your verified, premium accommodation
- Leave a review and rating after your stay

### For Admins

**1. Dashboard Overview**
- Monitor total active properties and users
- View recent bookings and transactions
- Track platform activity

**2. Property Verification**
- Review new property submissions
- Check property photos and descriptions
- Verify location and amenities
- Approve or request changes for listings

**3. User Management**
- View all registered users
- Manage user permissions
- Handle user support requests
- Monitor suspicious activities

**4. Quality Control**
- Ensure properties meet platform standards
- Remove properties that violate guidelines
- Maintain platform reputation
- Review user feedback and ratings

---

## ✨ Key Features

✅ **Multi-Role System** - Admin, owner, and renter functionalities  
✅ **Property Verification** - Quality control and trust building  
✅ **Secure Authentication** - Email/password with JWT  
✅ **Property Management** - Easy listing, updating, and removal  
✅ **Advanced Search** - Filter by location, dates, and property type  
✅ **Responsive Design** - Works perfectly on desktop and mobile  
✅ **Booking System** - Seamless reservation management  
✅ **User Profiles** - Personalized dashboards for all users  
✅ **Review System** - Community feedback and ratings  

---

## Getting Started

XOOMS is fully containerised. One command brings up the database, the API and the web frontend.

### What You Need

- [Docker](https://docs.docker.com/get-docker/) with Docker Compose v2
- Git

### Quick Start (Docker)

```bash
git clone https://github.com/vaibhav-sahni/staymadesimple.git
cd staymadesimple

# Create a .env file next to compose.yaml
cat > .env <<'ENV'
DB_PASSWORD=choose-a-db-password
SECRET_KEY=choose-a-long-random-secret
ENV

# Build and start everything
docker compose up --build
```

Once the containers are healthy:

| Service  | URL                            |
|----------|--------------------------------|
| Frontend | http://localhost:8080          |
| API      | http://localhost:8000          |
| API docs | http://localhost:8000/docs     |

The frontend's nginx proxies `/api/*` to the API container, so the browser only needs to talk to port 8080.

### Services

| Service | Image / Build        | Description |
|---------|----------------------|-------------|
| `db`    | `./db` (PostgreSQL 16) | On first start, creates `auth_db` and `rental_db`, applies `V4_schema_with_customers.sql` and loads `V4_seed_data.sql` |
| `api`   | `./Dockerfile` (Python 3.12) | FastAPI app served by uvicorn on port 8000, runs as a non-root user, exposes `/health` |
| `web`   | `./app/frontend/Dockerfile` | React app built with Vite, served by nginx on port 80 (mapped to 8080) |

### Useful Commands

```bash
docker compose up -d --build   # start in the background
docker compose logs -f api     # follow API logs
docker compose down            # stop containers (data is kept)
docker compose down -v         # stop and delete the database volume
```

> The database init scripts only run on the first start, when the `pgdata` volume is empty. To re-seed, run `docker compose down -v` and start again.

---

## Running Without Docker (Development)

Requires Node.js 18+, Python 3.9+ and a local PostgreSQL.

**Database**

```bash
createdb auth_db
createdb rental_db
# Apply V4_schema_with_customers.sql (split at "SECTION B - RENTAL DB" between the two
# databases) and V4_seed_data.sql, as done in db/init/01-init.sh
```

**Backend**

```bash
python3 -m venv venv
source venv/bin/activate    # venv\Scripts\activate on Windows
pip install -r requirements.txt

export AUTH_DATABASE_URL="postgresql://postgres:password@localhost:5432/auth_db"
export RENTAL_DATABASE_URL="postgresql://postgres:password@localhost:5432/rental_db"
export SECRET_KEY="your-secret-key-here"

uvicorn app.main:app --reload --port 8000
```

**Frontend** (new terminal)

```bash
cd app/frontend
npm install
npm run dev
```

---

## 🌐 Using the API

The backend provides a REST API for all operations. Here are some common endpoints:

### Authentication

**Login:**
```
POST /login
Body: { "email": "user@example.com", "password": "password" }
```

**Sign Up:**
```
POST /signup
Body: { "email": "user@example.com", "password": "password", "name": "John Doe" }
```

### Properties

**Search Properties:**
```
GET /api/properties?location=Bangalore&check_in=2026-07-01&check_out=2026-07-05
```

**Get Property Details:**
```
GET /api/properties/{property_id}
```

**Add New Property (Owner):**
```
POST /api/properties
Body: { "name": "...", "location": "...", "price": "...", ... }
```

### Bookings

**Create Booking:**
```
POST /api/bookings
Body: { "property_id": "...", "check_in": "...", "check_out": "..." }
```

**Get My Bookings:**
```
GET /api/bookings/my-bookings
```

> For complete API documentation, visit **http://localhost:8000/docs** when the backend is running.

---

## 📋 Environment Setup

### Docker (root `.env`)

| Variable      | Purpose |
|---------------|---------|
| `DB_PASSWORD` | Password for the PostgreSQL `postgres` user, shared by the `db` and `api` containers |
| `SECRET_KEY`  | Secret used by the API to sign JWTs |

The API container receives `AUTH_DATABASE_URL` and `RENTAL_DATABASE_URL` from `compose.yaml`, so you do not need to set them yourself. The `.env` file is git-ignored.

---

## 📁 Project Structure

```
staymadesimple/
├── app/
│   ├── main.py                # FastAPI entry point (includes /health)
│   ├── auth.py, bookings.py, properties.py, owner.py, admin.py, customers.py
│   └── frontend/              # React + Vite web interface
│       ├── Dockerfile         # Multi-stage build: Node -> nginx
│       └── nginx.conf         # Serves the UI and proxies /api to the API
├── db/
│   ├── Dockerfile             # PostgreSQL 16 image
│   └── init/01-init.sh        # Creates databases, applies schema and seed data
├── V4_schema_with_customers.sql
├── V4_seed_data.sql
├── Dockerfile                 # API image
├── compose.yaml               # db + api + web
├── requirements.txt
└── README.md
```

---

## Common Tasks

### How to Add a New Property (As Owner)

1. Log in to your account
2. Go to "My Properties" or "Add Property"
3. Fill in property details:
   - Property name and description
   - Location/address
   - Number of bedrooms, bathrooms
   - Amenities (WiFi, AC, Kitchen, etc.)
   - Price per night
   - Upload clear photos
4. Click "Submit for Verification"
5. Wait for admin approval (usually within 24 hours)
6. Once verified, your property appears in search results

### How to Book a Property (As Renter)

1. Log in or create an account
2. Use the search bar to find properties
3. Filter by location and dates needed
4. Browse verified properties and read descriptions
5. Click a property to see full details and photos
6. Select your check-in and check-out dates
7. Click "Book Now"
8. Review booking details and confirm the booking

### How to Verify Properties (As Admin)

1. Log in to admin dashboard
2. Go to "Pending Verification"
3. Review property details and photos
4. Check if property meets quality standards
5. Click "Approve" or "Request Changes"
6. Property goes live after approval
7. Rejected properties get feedback for improvement

---

## Technology Stack (Brief Overview)

**Frontend:** React with TypeScript for the user interface  
**Backend:** FastAPI for reliable APIs  
**Database:** PostgreSQL for data storage  
**Authentication:** Secure JWT-based login system  
**Deployment:** Docker & Docker Compose (nginx, uvicorn, PostgreSQL 16)  
**Styling:** Tailwind CSS for responsive design  

---

## 🤝 Contributing

Found a bug or have an idea? We'd love your help!

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/your-idea`
3. Make your changes
4. Commit: `git commit -m "Add your change"`
5. Push: `git push origin feature/your-idea`
6. Open a Pull Request

---

## 👤 Authors

Built by

-[Vaibhav Sahni](https://github.com/vaibhav-sahni) 
-[Siddharth Verma](https://github.com/Siddharthiiitd) 
-[Pramag Basantia](https://github.com/Pramag08)

---

**Version:** 1.0.0  
**Last Updated:** December 2026
