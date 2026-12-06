from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models

from core.models import BusinessModel
from organizations.models import Branch


class UserManager(BaseUserManager):
    def create_user(self, employee_number, business, pin, **extra_fields):
        if not employee_number:
            raise ValueError('employee_number is required')
        if not business:
            raise ValueError('business is required')
        if not pin:
            raise ValueError('PIN is required')

        user = self.model(
            employee_number=employee_number,
            business=business,
            **extra_fields,
        )
        user.set_password(pin)
        user.save(using=self._db)
        return user

    def create_superuser(self, employee_number, business, pin, **extra_fields):
        extra_fields.setdefault('role', 'owner')
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_active', True)
        extra_fields.setdefault('must_change_pin', False)
        return self.create_user(employee_number, business, pin, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin, BusinessModel):
    ROLE_OWNER = 'owner'
    ROLE_HR = 'hr'
    ROLE_MANAGER = 'manager'
    ROLE_CASHIER = 'cashier'
    ROLE_STOCK_CLERK = 'stock_clerk'
    ROLE_CHOICES = [
        (ROLE_OWNER, 'Owner'),
        (ROLE_HR, 'HR'),
        (ROLE_MANAGER, 'Manager'),
        (ROLE_CASHIER, 'Cashier'),
        (ROLE_STOCK_CLERK, 'Stock clerk'),
    ]

    password = models.CharField(max_length=128, db_column='pin_hash')
    employee_number = models.CharField(max_length=30)
    full_name = models.CharField(max_length=200)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    can_change_prices = models.BooleanField(default=False)
    must_change_pin = models.BooleanField(default=True)
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    objects = UserManager()

    USERNAME_FIELD = 'id'
    REQUIRED_FIELDS = ['employee_number', 'business', 'full_name', 'role']

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'employee_number'],
                name='unique_employee_per_business',
            ),
        ]

    def __str__(self):
        return f'{self.employee_number} - {self.full_name}'


class UserBranch(BusinessModel):
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='branch_assignments',
    )
    branch = models.ForeignKey(
        Branch,
        on_delete=models.CASCADE,
        related_name='user_assignments',
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['business', 'user', 'branch'],
                name='unique_user_branch_assignment',
            ),
        ]

# Create your models here.
