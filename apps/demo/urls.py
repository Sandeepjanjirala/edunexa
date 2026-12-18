from django.urls import path

from . import views

urlpatterns = [
    path("", views.landing, name="home"),
    path("demo/", views.select_role, name="demo_select"),
    path("demo/login/<slug:role>/", views.demo_login, name="demo_login"),
    path("demo/exit/", views.demo_exit, name="demo_exit"),
    path("demo/preview/", views.simulate, name="demo_simulate"),
]
