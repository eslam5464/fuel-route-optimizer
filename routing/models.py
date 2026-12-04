"""Database models for the routing app."""

from django.db import models


class Place(models.Model):
    """A US city or town with its centroid, from the US Census Gazetteer.

    Used twice: offline, to geocode fuel stations by (city, state); and per request,
    to resolve "City, ST" inputs locally so they cost no external API call.
    One row per (state, key); the loader keeps the best candidate when names collide.

    Attributes:
        state: Two-letter USPS state code.
        key: Normalized name from `place_names.place_key`, used for lookups.
        name: Census name as published, for display (e.g. "Tomah city").
        kind: Where the row came from: place, county subdivision, or alias.
        lat: Latitude of the Census internal point, in degrees.
        lon: Longitude of the Census internal point, in degrees.
        land_sqmi: Land area in square miles, used to rank autocomplete suggestions.
    """

    class Kind(models.TextChoices):
        PLACE = "place", "Incorporated place or CDP"
        COUSUB = "cousub", "County subdivision (town/township)"
        ALIAS = "alias", "First part of a consolidated name"

    state = models.CharField(max_length=2)
    key = models.CharField(max_length=120, help_text="Normalized name, see place_names.place_key")
    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    lat = models.FloatField()
    lon = models.FloatField()
    land_sqmi = models.FloatField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["state", "key"], name="uniq_place_state_key")
        ]
        # Autocomplete searches by key prefix in every state; the unique index above
        # starts with state, so it cannot serve that search.
        indexes = [models.Index(fields=["key"], name="place_key_idx")]

    def __str__(self) -> str:
        return f"{self.name}, {self.state}"


class FuelStation(models.Model):
    """A truck stop from the fuel price file, geocoded offline by `load_stations`.

    Attributes:
        opis_id: Truck stop ID from the file; unique after duplicates are merged.
        name: Truck stop name.
        address: Highway and exit text from the file (e.g. "I-44, EXIT 283").
        city: City as written in the file.
        state: Two-letter USPS state code.
        rack_id: Fuel rack ID from the file, when present.
        retail_price: Price per gallon in USD, exactly as in the file.
        lat: Latitude in degrees (city centroid).
        lon: Longitude in degrees (city centroid).
        geocode_source: Which source gave the coordinates.
    """

    class GeocodeSource(models.TextChoices):
        GAZETTEER = "gazetteer", "US Census Gazetteer city centroid"
        NOMINATIM = "nominatim", "OpenStreetMap Nominatim (cached)"

    opis_id = models.PositiveIntegerField(unique=True)
    name = models.CharField(max_length=200)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=2)
    rack_id = models.PositiveIntegerField(null=True, blank=True)
    # Exact price from the file (it has up to 8 decimals); money is rounded only for output.
    retail_price = models.DecimalField(max_digits=12, decimal_places=8)
    lat = models.FloatField()
    lon = models.FloatField()
    geocode_source = models.CharField(max_length=20, choices=GeocodeSource.choices)

    def __str__(self) -> str:
        return f"{self.name} ({self.city}, {self.state}) ${self.retail_price}"
